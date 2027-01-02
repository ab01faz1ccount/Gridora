"""Applying operations to a workbook: validation, ownership of every target, history, undo.

Heavy work never holds an HTTP request open: the apply route queues an `operation` job and waits a
short time for it (see api/v1/operations.py). The job runs `run_operation`, which takes the same
row lock as a cell edit, so an operation and an edit can never interleave.
"""

from __future__ import annotations

import uuid
from typing import Any

from gridora_contracts.models import (
    CellPatchDelta,
    CellsChangedResult,
    ErrorDetail,
    Operation,
    OperationDescriptor,
    OperationRequest,
    PreviewResult,
    SheetRangeTarget,
    TableSource,
    Target,
    ValidationError,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..composition.exec_context import EngineExecContext
from ..composition.wiring import Services
from ..core.errors import DomainError
from ..db.models import Document, StoredFile, WorkbookRow
from ..db.repos.owned import get_owned
from . import history as history_service
from . import row_moves
from . import tables as table_service
from . import workbooks as wb_service
from .working_copies import Entry

PREVIEW_LIMIT = 100


def details_of(errors: list[ValidationError]) -> list[ErrorDetail]:
    return [ErrorDetail(code=e.code, path=e.path, message=e.message, hint=e.hint) for e in errors]


def descriptor_for(services: Services, op_type: str) -> OperationDescriptor:
    for d in services.executor.describe_all():
        if d.type == op_type:
            return d
    raise DomainError(
        "validation_failed",
        details=[ErrorDetail(code="operation.unknown", path="/type", message=op_type[:60])],
    )


async def verify_targets(
    db: AsyncSession, owner_id: uuid.UUID, doc: WorkbookRow, op: Operation
) -> None:
    """EVERY target (primary and extra) must belong to the user. Modules never look ids up."""
    primary = op.target
    if not isinstance(primary, SheetRangeTarget):
        raise DomainError(
            "validation_failed",
            details=[
                ErrorDetail(
                    code="target.mismatch", path="/target", message="a workbook needs a sheet range"
                )
            ],
        )
    if primary.range.sheet_id not in {s["id"] for s in doc.meta_json.get("sheets", [])}:
        raise DomainError("not_found")
    for t in op.extra_targets:
        await verify_one(db, owner_id, t)


async def verify_one(db: AsyncSession, owner_id: uuid.UUID, t: Target) -> None:
    if isinstance(t, SheetRangeTarget):
        rows = (
            await db.execute(select(WorkbookRow.meta_json).where(WorkbookRow.owner_id == owner_id))
        ).scalars()
        if any(t.range.sheet_id == s["id"] for meta in rows for s in meta.get("sheets", [])):
            return
        raise DomainError("not_found")
    table_id = getattr(t, "table_id", None)
    if isinstance(table_id, str):
        doc = (
            await db.execute(
                select(Document).where(
                    Document.id == _uuid_or_404(table_id),
                    Document.owner_id == owner_id,
                    Document.kind == "table",
                )
            )
        ).scalar_one_or_none()
        if doc is not None:
            return
    raise DomainError("not_found")


def _uuid_or_404(raw: str) -> uuid.UUID:
    try:
        return uuid.UUID(raw)
    except ValueError:
        raise DomainError("not_found") from None


def check_confirmation(desc: OperationDescriptor, confirmed: bool) -> None:
    if desc.destructive and not confirmed:
        raise DomainError(
            "operation_conflict",
            "This operation changes your data in place. Confirm to continue.",
            details=[
                ErrorDetail(
                    code="operation.confirm_required",
                    path="/confirm_destructive",
                    message="resend with confirm_destructive=true",
                )
            ],
        )


def exec_context(services: Services, row: WorkbookRow, entry: Entry) -> EngineExecContext:
    return EngineExecContext(
        services.engine,
        entry.handle,
        user_id=str(row.owner_id),
        workspace_id=str(row.workspace_id),
        store=services.table_store,
        sheet_map=entry.sheet_map,
    )


async def preview(
    db: AsyncSession, st: Any, owner_id: uuid.UUID, doc_id: str, op: Operation
) -> PreviewResult:
    row = await get_owned(db, WorkbookRow, owner_id, doc_id)
    desc = descriptor_for(st.services, op.type)
    if not desc.supports_preview:
        raise DomainError(
            "operation_conflict",
            details=[ErrorDetail(code="operation.no_preview", message=desc.type)],
        )
    await verify_targets(db, owner_id, row, op)
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    ctx = exec_context(st.services, row, entry)
    errors = await st.copies.call(entry, st.services.executor.validate, op, ctx)
    if errors:
        raise DomainError("validation_failed", details=details_of(errors))
    try:
        result: PreviewResult = await st.copies.call(
            entry, st.services.executor.preview, op, ctx, PREVIEW_LIMIT
        )
    except DomainError:
        raise
    except Exception as exc:
        # a bad form (wrong arity, text in a sum...) is user input, not a server fault
        mapped = table_service.translate(exc)
        if mapped is None:
            raise
        raise mapped from None
    return result


def makes_a_table(desc: OperationDescriptor, op: Operation) -> bool:
    """The result is a NEW table (always, or because the source is a sheet range), not a change."""
    if desc.creates_table:
        return True
    return desc.sheet_output == "new_table" and op.target.kind == "sheet_range"


async def run_table_making_operation(
    st: Any, owner_id: uuid.UUID, doc_id: str, req: OperationRequest
) -> str:
    """A job body. The workbook is not changed and gets no history entry (there is nothing to undo
    in it); the result is a new table of the workspace and the job's result_ref is its id."""
    from . import tables as table_service  # tables imports this module

    op = req.operation
    async with st.sessionmaker() as db:
        row = await history_service.lock_workbook(db, owner_id, doc_id)
        await verify_targets(db, owner_id, row, op)
        history_service.check_base(req.base_seq, await history_service.head_seq(db, row.id))
        entry = await wb_service.ensure_open(
            db,
            st.services,
            st.copies,
            st.layout,
            row,
            time_limit=st.settings.import_timeout_seconds,
        )
        await history_service.ensure_room(db, row)
        ctx = exec_context(st.services, row, entry)
        errors = await st.copies.call(entry, st.services.executor.validate, op, ctx)
        if errors:
            raise DomainError("validation_failed", details=details_of(errors))
        result = await st.copies.call(entry, st.services.executor.apply, op, ctx)
        source = (
            TableSource(workbook_id=str(row.id), range=op.target.range)
            if isinstance(op.target, SheetRangeTarget)
            else None
        )
        label = (await db.get(StoredFile, row.file_id)) if row.file_id else None
        return await table_service.adopt_created_table(
            db,
            st,
            owner_id,
            workspace_id=row.workspace_id,
            source_name=label.display_name if label else "",
            source=source,
            result=result,
        )


async def run_operation(
    st: Any, owner_id: uuid.UUID, doc_id: str, req: OperationRequest
) -> CellsChangedResult:
    """Own session and transaction (called from the job runner). Atomic: all or nothing."""
    op = req.operation
    async with st.sessionmaker() as db:
        row = await history_service.lock_workbook(db, owner_id, doc_id)
        desc = descriptor_for(st.services, op.type)
        check_confirmation(desc, req.confirm_destructive)
        await verify_targets(db, owner_id, row, op)
        head = await history_service.head_seq(db, row.id)
        history_service.check_base(req.base_seq, head)
        entry = await wb_service.ensure_open(
            db,
            st.services,
            st.copies,
            st.layout,
            row,
            time_limit=st.settings.import_timeout_seconds,
        )
        await history_service.ensure_room(db, row)
        ctx = exec_context(st.services, row, entry)
        errors = await st.copies.call(entry, st.services.executor.validate, op, ctx)
        if errors:
            raise DomainError("validation_failed", details=details_of(errors))
        rows = None
        if op.type in row_moves.ROW_OPS and isinstance(op.target, SheetRangeTarget):
            rows = await row_moves.snapshot(
                st.services.engine, st.copies, entry, row, op.target.range
            )
        result = await st.copies.call(entry, st.services.executor.apply, op, ctx)
        if result.status != "ok" or result.delta is None:
            raise DomainError(
                "operation_conflict",
                details=[
                    ErrorDetail(code="operation.no_change", message="the operation changed nothing")
                ]
                + details_of(list(result.errors)),
            )
        delta = result.delta
        if (
            rows is not None
            and isinstance(delta, CellPatchDelta)
            and isinstance(op.target, SheetRangeTarget)
        ):
            delta, _rows = row_moves.record_moves(row, rows, delta, op.target.range, op.type)
        h = await history_service.record_entry(db, st.copies, row, op, delta, desc.label)
        if isinstance(delta, CellPatchDelta) and delta.after:
            history_service.grow_dimensions(
                row,
                delta.sheet_id,
                max(c.r for c in delta.after) + 1,
                max(c.c for c in delta.after) + 1,
            )
        await history_service.commit_or_drop(db, st.copies, row.id)
        sheet = (
            delta.sheet_id if isinstance(delta, CellPatchDelta) else next(iter(entry.sheet_map), "")
        )
        return CellsChangedResult(
            history_entry=history_service.entry_out(h),
            sheet_id=sheet,
            cells=list(delta.after) if isinstance(delta, CellPatchDelta) else [],
            others=history_service.others_of(delta),
        )
