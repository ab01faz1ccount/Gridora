"""Data Tables: metadata and the current-version pointer live in Postgres, the immutable Parquet
versions in the table store (packages/dataops, reached only through the TableStore protocol).

The store raises its own typed errors; they are recognised here by their attributes (this package
never imports dataops) and mapped to the API envelope.
"""

from __future__ import annotations

import shutil
import uuid
from typing import Any

from gridora_contracts.models import (
    CellPatchDelta,
    CellsChangedResult,
    Column,
    CreateTableRequest,
    DataTable,
    ErrorDetail,
    FromRangeRequest,
    Operation,
    Range,
    SheetRangeTarget,
    TablePreview,
    TableRows,
    TableSource,
    TableVersionDelta,
    ToSheetRequest,
)
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from ..core.errors import DomainError
from ..db.models import DataTableRow, Document, User, WorkbookRow
from ..db.repos.owned import get_owned
from ..storage.layout import StorageLayout
from . import history as history_service
from . import operations as ops_service
from . import quotas
from . import workbooks as wb_service

MAX_ROWS_PER_CREATE = 10_000
MAX_PAGE = 1_000

_NOT_FOUND = {"table_not_found"}
_CONFLICT = {
    "range_has_formulas",
    "would_overwrite",
    "too_large_for_history",
    "version_conflict",
    "version_unavailable",
    "pipeline_aborted",
    "rollback_incomplete",
}
_BAD_REQUEST = {"not_implemented"}


def translate(exc: BaseException) -> DomainError | None:
    """A dataops error (attributes `code`, `message`, `errors`) as a DomainError, else None."""
    code, message = getattr(exc, "code", None), getattr(exc, "message", None)
    if not (isinstance(code, str) and isinstance(message, str) and hasattr(exc, "errors")):
        return None
    top = (
        "not_found"
        if code in _NOT_FOUND
        else "operation_conflict"
        if code in _CONFLICT
        else "bad_request"
        if code in _BAD_REQUEST
        else "internal_error"
        if code == "owner_unknown"
        else "validation_failed"
    )
    errs = [
        e for e in (getattr(exc, "errors", None) or []) if hasattr(e, "code") and hasattr(e, "path")
    ]
    # errors carry a path (which field is wrong) and a hint; else fall back to code and message
    details = [
        ErrorDetail(code=e.code, path=e.path, message=e.message, hint=e.hint) for e in errs
    ] or [ErrorDetail(code=code, message=message)]
    return DomainError(top, message, details=details)


async def _run(fn: Any, *args: Any, **kw: Any) -> Any:
    try:
        return await run_in_threadpool(fn, *args, **kw)
    except DomainError:
        raise
    except Exception as exc:
        mapped = translate(exc)
        if mapped is None:
            raise
        raise mapped from None


async def run_blocking(fn: Any, *args: Any) -> Any:
    """A blocking store call in a worker thread; dataops errors become typed API errors."""
    return await _run(fn, *args)


def store_for(st: Any, owner_id: uuid.UUID) -> Any:
    """The table store bound to one owner (the contract methods without a context need it)."""
    store = st.services.table_store
    return store.for_owner(str(owner_id)) if hasattr(store, "for_owner") else store


def table_out(row: DataTableRow) -> DataTable:
    return DataTable.model_validate(row.meta_json)


def _canonical(dt: DataTable, workspace_id: uuid.UUID, source: TableSource | None) -> DataTable:
    """The API's id form (hyphenated UUID, the same as the document registry) and workspace."""
    return dt.model_copy(
        update={"id": str(uuid.UUID(dt.id)), "workspace_id": str(workspace_id), "source": source}
    )


async def _stage(
    db: AsyncSession, owner_id: uuid.UUID, workspace_id: uuid.UUID, dt: DataTable
) -> DataTableRow:
    """Add the document and table rows to the caller's transaction (no commit)."""
    tid = uuid.UUID(dt.id)
    row = DataTableRow(
        id=tid,
        owner_id=owner_id,
        workspace_id=workspace_id,
        name=dt.name,
        current_version=dt.version,
        meta_json=dt.model_dump(mode="json", exclude_none=True),
    )
    db.add(Document(id=tid, owner_id=owner_id, kind="table"))
    await db.flush()
    db.add(row)
    return row


async def require_room(db: AsyncSession, st: Any, owner_id: uuid.UUID) -> None:
    """Called after the store wrote and before commit: over the limit, the caller's cleanup
    removes the new files."""
    user = await db.get(User, owner_id)
    if user is not None:
        await quotas.check_storage(db, st.settings, user, 0)


async def _register(
    db: AsyncSession, st: Any, owner_id: uuid.UUID, workspace_id: uuid.UUID, dt: DataTable
) -> DataTableRow:
    """Record a table the store just created. If the database refuses, the files are removed."""
    try:
        await require_room(db, st, owner_id)
        row = await _stage(db, owner_id, workspace_id, dt)
        await db.commit()
    except BaseException:
        await db.rollback()
        remove_table_files(st.layout, owner_id, [uuid.UUID(dt.id)])
        raise
    return row


def derived_name(operation_label: str, source_name: str) -> str:
    """'Join — Sales': what the new table is and where it came from."""
    return f"{operation_label} — {source_name}"[:200]


async def adopt_created_table(
    db: AsyncSession,
    st: Any,
    owner_id: uuid.UUID,
    *,
    workspace_id: uuid.UUID,
    source_name: str,
    source: TableSource | None,
    result: Any,
    source_table_id: uuid.UUID | None = None,
) -> str:
    """The executor wrote a NEW table (join, group_aggregate, pivot, compare_tables, a sheet-range
    filter ...): record it in the source's workspace. The source gets no history entry (it did not
    change); deleting the new table is the undo. Returns the new table's id."""
    store = store_for(st, owner_id)
    d = result.delta
    created = (
        result.status == "ok"
        and isinstance(d, TableVersionDelta)
        and d.from_version == 0
        and (source_table_id is None or uuid.UUID(d.table_id) != source_table_id)
    )
    if not created or not isinstance(d, TableVersionDelta):
        if isinstance(d, TableVersionDelta) and d.from_version == 0:
            _quiet(store.discard_table, str(owner_id), d.table_id)  # whatever a refused run wrote
        raise DomainError(
            "validation_failed" if result.errors else "operation_conflict",
            details=ops_service.details_of(list(result.errors))
            or [
                ErrorDetail(
                    code="operation.unsupported_output",
                    message="the operation did not produce a new table",
                )
            ],
        )
    try:
        dt: DataTable = await _run(store.restore_version, d.table_id, d.to_version)
        dt = _canonical(
            dt.model_copy(update={"name": derived_name(dt.name, source_name)}), workspace_id, source
        )
        await _register(db, st, owner_id, workspace_id, dt)
    except BaseException:
        _quiet(store.discard_table, str(owner_id), d.table_id)
        raise
    return str(uuid.UUID(d.table_id))


def _quiet(fn: Any, *args: Any) -> None:
    try:
        fn(*args)
    except Exception:  # noqa: BLE001, S110 - cleanup is best effort
        pass


async def delete_table(db: AsyncSession, st: Any, owner_id: uuid.UUID, raw_id: str) -> None:
    """Remove a table with its history, charts and files (the document row cascades to them)."""
    row = await get_owned(db, DataTableRow, owner_id, raw_id)
    tid = row.id
    await db.execute(delete(Document).where(Document.id == tid, Document.owner_id == owner_id))
    await db.commit()
    remove_table_files(st.layout, owner_id, [tid])


def remove_table_files(layout: StorageLayout, owner_id: uuid.UUID, ids: list[uuid.UUID]) -> None:
    for tid in ids:
        shutil.rmtree(layout.table_path(str(owner_id), str(tid), 1).parent, ignore_errors=True)


async def create_table(
    db: AsyncSession, st: Any, owner_id: uuid.UUID, workspace_id: uuid.UUID, req: CreateTableRequest
) -> DataTable:
    if len(req.rows) > MAX_ROWS_PER_CREATE:
        raise DomainError(
            "validation_failed",
            details=[
                ErrorDetail(
                    code="rows.too_many",
                    path="/rows",
                    message=f"at most {MAX_ROWS_PER_CREATE} rows; use a sheet range for more",
                )
            ],
        )
    ctx = _WorkspaceCtx(str(owner_id), str(workspace_id))
    store = store_for(st, owner_id)
    dt: DataTable = await _run(
        store.create_from_rows,
        ctx,
        req.name.strip() or "Table",
        [c.model_dump() for c in req.columns],
        req.rows,
    )
    dt = _canonical(dt, workspace_id, None)
    await _register(db, st, owner_id, workspace_id, dt)
    return dt


class _WorkspaceCtx:
    """The two attributes the store reads from an ExecContext when no workbook is involved."""

    def __init__(self, user_id: str, workspace_id: str) -> None:
        self.user_id, self.workspace_id = user_id, workspace_id


async def from_range(
    db: AsyncSession, st: Any, owner_id: uuid.UUID, req: FromRangeRequest
) -> DataTable | TablePreview:
    row = await get_owned(db, WorkbookRow, owner_id, req.workbook_id)
    if req.range.sheet_id not in {s["id"] for s in row.meta_json.get("sheets", [])}:
        raise DomainError("not_found")
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    ctx = ops_service.exec_context(st.services, row, entry)
    store = store_for(st, owner_id)
    result = await st.copies.call(
        entry,
        lambda: _guarded(
            store.sheet_range_to_table,
            ctx,
            req.range,
            req.header_row,
            req.dtype_overrides,
            req.preview,
            req.name,
        ),
    )
    if req.preview:
        return TablePreview.model_validate(result.model_dump())
    source = TableSource(workbook_id=str(row.id), range=req.range, link="snapshot")
    dt = _canonical(result, row.workspace_id, source)
    await _register(db, st, owner_id, row.workspace_id, dt)
    return dt


def _guarded(fn: Any, *args: Any) -> Any:
    """Blocking: runs inside copies.call (a worker thread holding the workbook lock)."""
    try:
        return fn(*args)
    except Exception as exc:
        mapped = translate(exc)
        if mapped is None:
            raise
        raise mapped from None


async def read_rows(
    db: AsyncSession,
    st: Any,
    owner_id: uuid.UUID,
    table_id: str,
    offset: int,
    limit: int,
    sort: str | None,
) -> TableRows:
    row = await get_owned(db, DataTableRow, owner_id, table_id)
    meta = table_out(row)
    page = await _run(
        store_for(st, owner_id).read_page,
        str(row.id),
        offset,
        min(limit, MAX_PAGE),
        sort,
        row.current_version,
    )
    return TableRows(
        table_id=str(row.id),
        version=row.current_version,
        columns=[Column.model_validate(c) for c in meta.columns],
        row_count=meta.row_count,
        offset=offset,
        rows=page,
    )


async def list_tables(
    db: AsyncSession, owner_id: uuid.UUID, workspace_id: uuid.UUID
) -> list[DataTable]:
    rows = (
        (
            await db.execute(
                select(DataTableRow)
                .where(DataTableRow.owner_id == owner_id, DataTableRow.workspace_id == workspace_id)
                .order_by(DataTableRow.created_at)
                .limit(1000)
            )
        )
        .scalars()
        .all()
    )
    return [table_out(r) for r in rows]


async def to_sheet(
    st: Any, owner_id: uuid.UUID, table_id: str, req: ToSheetRequest
) -> CellsChangedResult:
    """Own session and transaction. The table's current version is written into the sheet."""
    async with st.sessionmaker() as db:
        trow = await get_owned(db, DataTableRow, owner_id, table_id)
        row = await history_service.lock_workbook(db, owner_id, req.workbook_id)
        if req.sheet_id not in {s["id"] for s in row.meta_json.get("sheets", [])}:
            raise DomainError("not_found")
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
        ctx = ops_service.exec_context(st.services, row, entry)
        anchor = Range(sheet_id=req.sheet_id, r0=req.row, c0=req.col, r1=req.row, c1=req.col)
        store = store_for(st, owner_id)
        delta = await st.copies.call(
            entry,
            lambda: _guarded(store.table_to_cells, str(trow.id), ctx, anchor, trow.current_version),
        )
        op = Operation(
            type="table_to_sheet",
            target=SheetRangeTarget(range=anchor),
            params={"table_id": str(trow.id), "version": trow.current_version},
        )
        h = await history_service.record_entry(
            db, st.copies, row, op, delta, f"Table “{trow.name}” to sheet"
        )
        if isinstance(delta, CellPatchDelta) and delta.after:
            history_service.grow_dimensions(
                row,
                delta.sheet_id,
                max(c.r for c in delta.after) + 1,
                max(c.c for c in delta.after) + 1,
            )
        await history_service.commit_or_drop(db, st.copies, row.id)
        return CellsChangedResult(
            history_entry=history_service.entry_out(h),
            sheet_id=req.sheet_id,
            cells=list(delta.after) if isinstance(delta, CellPatchDelta) else [],
            others=history_service.others_of(delta),
        )
