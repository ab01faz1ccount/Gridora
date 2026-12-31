"""Operations on a Data Table, with version history and undo/redo.

Every table version is an immutable Parquet file. An operation writes version N+1 and the history
entry records TableVersionDelta(table, N, N+1); undo and redo only move the current-version pointer
that Postgres owns (a swap, no data is rewritten). Only in-place operations are supported: one that
creates another table (a pivot) is refused and what it wrote is removed.
"""

from __future__ import annotations

import uuid
from typing import Any

from gridora_contracts.models import (
    DataTable,
    DataTableTarget,
    ErrorDetail,
    HistoryEntry,
    Operation,
    OperationRequest,
    PreviewResult,
    TableChangedResult,
    TableToolRunRequest,
    TableVersionDelta,
)
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from ..core.errors import DomainError
from ..db.models import DataTableRow, HistoryRow, ToolRow
from ..db.repos.owned import get_owned, parse_id
from . import charts as chart_service
from . import history as history_service
from . import operations as ops_service
from . import tables as table_service
from . import tools as tool_service


async def lock_table(db: AsyncSession, owner_id: uuid.UUID, raw_id: str) -> DataTableRow:
    row = (
        await db.execute(
            select(DataTableRow)
            .where(DataTableRow.id == parse_id(raw_id), DataTableRow.owner_id == owner_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if row is None:
        raise DomainError("not_found")
    return row


def _mismatch(message: str) -> DomainError:
    return DomainError(
        "validation_failed",
        details=[ErrorDetail(code="target.mismatch", path="/target", message=message)],
    )


async def _pinned(
    db: AsyncSession, owner_id: uuid.UUID, row: DataTableRow, op: Operation
) -> Operation:
    """The primary target must be this table; its version is pinned to the current pointer."""
    t = op.target
    if not isinstance(t, DataTableTarget) or t.table_id != str(row.id):
        raise _mismatch("a table operation must target that table")
    for extra in op.extra_targets:
        await ops_service.verify_one(db, owner_id, extra)
    return op.model_copy(update={"target": t.model_copy(update={"version": row.current_version})})


def _ctx(st: Any, owner_id: uuid.UUID, row: DataTableRow) -> chart_service.TableOnlyContext:
    return chart_service.TableOnlyContext(
        str(owner_id), str(row.workspace_id), st.services.table_store
    )


async def _call(fn: Any, *args: Any) -> Any:
    try:
        return await run_in_threadpool(fn, *args)
    except DomainError:
        raise
    except Exception as exc:
        mapped = table_service.translate(exc)
        if mapped is None:
            raise
        raise mapped from None


async def preview(
    db: AsyncSession, st: Any, owner_id: uuid.UUID, table_id: str, op: Operation
) -> PreviewResult:
    row = await get_owned(db, DataTableRow, owner_id, table_id)
    op = await _pinned(db, owner_id, row, op)
    ctx = _ctx(st, owner_id, row)
    ex = st.services.executor
    errors = await _call(ex.validate, op, ctx)
    if errors:
        raise DomainError("validation_failed", details=ops_service.details_of(errors))
    result: PreviewResult = await _call(ex.preview, op, ctx, ops_service.PREVIEW_LIMIT)
    return result


def _meta_at(row: DataTableRow, dt: DataTable) -> dict[str, Any]:
    """Columns and row count of version `dt`; name, workspace and source stay as they were."""
    return {
        **row.meta_json,
        "version": dt.version,
        "row_count": dt.row_count,
        "columns": [c.model_dump(mode="json", exclude_none=True) for c in dt.columns],
    }


async def run_operation(st: Any, owner_id: uuid.UUID, table_id: str, req: OperationRequest) -> str:
    """Own session and transaction (a job body). Returns the job's result_ref: the history seq it
    created, or the id of the new table when the operation creates one (`creates_table`)."""
    async with st.sessionmaker() as db:
        row = await lock_table(db, owner_id, table_id)
        op = await _pinned(db, owner_id, row, req.operation)
        desc = ops_service.descriptor_for(st.services, op.type)
        ops_service.check_confirmation(desc, req.confirm_destructive)
        history_service.check_base(req.base_seq, await history_service.head_seq(db, row.id))
        ctx = _ctx(st, owner_id, row)
        ex = st.services.executor
        errors = await _call(ex.validate, op, ctx)
        if errors:
            raise DomainError("validation_failed", details=ops_service.details_of(errors))
        result = await _call(ex.apply, op, ctx)
        store = table_service.store_for(st, owner_id)
        if (
            desc.creates_table
        ):  # the source stays as it is; the result is a new table of the workspace
            return await _adopt_created_table(db, st, owner_id, row, result)
        delta = result.delta
        in_place = (
            result.status == "ok"
            and isinstance(delta, TableVersionDelta)
            and uuid.UUID(delta.table_id) == row.id
            and delta.from_version == row.current_version
            and result.output is None
        )
        if not in_place or not isinstance(delta, TableVersionDelta):
            _discard(store, owner_id, row, result)
            raise DomainError(
                "operation_conflict",
                details=[
                    ErrorDetail(
                        code="operation.unsupported_output"
                        if result.status == "ok"
                        else "operation.no_change",
                        message="the operation did not produce a new version of this table",
                    )
                ]
                + ops_service.details_of(list(result.errors)),
            )
        try:
            dt: DataTable = await _call(store.restore_version, str(row.id), delta.to_version)
            stale = await _drop_redo_tail(db, row)
            row.seq_counter += 1
            h = HistoryRow(
                document_id=row.id,
                owner_id=owner_id,
                seq=row.seq_counter,
                operation_json=op.model_dump(mode="json"),
                delta_json=delta.model_dump(mode="json"),
                label=desc.label,
                undone=False,
            )
            db.add(h)
            row.current_version = delta.to_version
            row.meta_json = _meta_at(row, dt)
            await table_service.require_room(db, st, owner_id)
            await db.commit()
        except BaseException:
            await db.rollback()
            store.discard_version(str(owner_id), str(row.id), delta.to_version)
            raise
        for v in stale:  # versions only a discarded redo tail referred to
            _quiet(store.discard_version, str(owner_id), str(row.id), v)
        return str(h.seq)


async def run_tool(
    st: Any, owner_id: uuid.UUID, table_id: str, tool_id: str, req: TableToolRunRequest
) -> str:
    """A saved `data_table` tool on this table (a job body). Every step is one table version and one
    undoable history entry; if anything fails, none is kept. A last step that creates a table
    (join, pivot, compare_tables ...) adds it to the workspace in the same transaction. Returns the
    job's result_ref: the seq of the last history entry, or the id of the new table."""
    async with st.sessionmaker() as db:
        row = await lock_table(db, owner_id, table_id)
        trow = await get_owned(db, ToolRow, owner_id, tool_id)
        tool_service.check_version(trow, req.tool_version)
        tool = tool_service.tool_out(trow)
        if tool.pipeline.input_kind != "data_table":
            raise _mismatch("this tool works on a sheet range, not on a Data Table")
        descs = [ops_service.descriptor_for(st.services, s.type) for s in tool.pipeline.steps]
        for i, dsc in enumerate(descs):
            if dsc.creates_table and i != len(descs) - 1:
                # later steps would run on the new table, which has its own history: not supported
                raise DomainError(
                    "operation_conflict",
                    details=[
                        ErrorDetail(
                            code="tool.unsupported_output",
                            path=f"/pipeline/steps/{i}/type",
                            message=(
                                f"'{dsc.type}' makes a new table, so it can only be the last step"
                            ),
                        )
                    ],
                )
            if not req.confirm_destructive:
                ops_service.check_confirmation(dsc, False)
        history_service.check_base(req.base_seq, await history_service.head_seq(db, row.id))
        target = DataTableTarget(table_id=str(row.id), version=row.current_version)
        ctx = _ctx(st, owner_id, row)
        ex = st.services.executor
        errors = await _call(ex.validate_tool, tool, target, ctx)
        if errors:
            raise DomainError("validation_failed", details=ops_service.details_of(errors))
        try:
            pipeline = ex.bind_tool(
                tool, req.inputs
            )  # a missing or wrong input is a 400, not a crash
        except Exception as exc:
            errs = getattr(exc, "errors", None)  # a DataOpsError: keep the path of every problem
            if errs:
                raise DomainError(
                    "validation_failed", details=ops_service.details_of(list(errs))
                ) from None
            mapped = table_service.translate(exc)
            if mapped is None:
                raise
            raise mapped from None
        for bound in pipeline.steps:  # a table passed as an input must belong to the caller
            for extra in bound.extra_targets:
                await ops_service.verify_one(db, owner_id, extra)
        results = await _call(ex.run_pipeline, pipeline, target, ctx)
        store = table_service.store_for(st, owner_id)
        creating = bool(descs) and descs[-1].creates_table
        deltas = [r.delta for r in results if isinstance(r.delta, TableVersionDelta)]
        failed = [r for r in results if r.status != "ok"]
        written = deltas[:-1] if creating else deltas  # new versions of THIS table, in order
        created = deltas[-1] if creating and deltas else None  # the new table of the last step
        chain_ok = not failed and len(deltas) == len(results)
        prev = row.current_version
        for d in written if chain_ok else []:
            chain_ok = (
                uuid.UUID(d.table_id) == row.id and d.from_version == prev and d.to_version != prev
            )
            prev = d.to_version
        if chain_ok and creating:
            chain_ok = (
                created is not None
                and created.from_version == 0
                and uuid.UUID(created.table_id) != row.id
            )
        if not chain_ok:
            for d in reversed(deltas):
                if uuid.UUID(d.table_id) == row.id:
                    if d.to_version != row.current_version:
                        _quiet(store.discard_version, str(owner_id), str(row.id), d.to_version)
                else:
                    _quiet(store.discard_table, str(owner_id), d.table_id)
            real = [e for r in failed for e in r.errors if e.code != "pipeline_aborted"]
            raise DomainError(
                "validation_failed" if real else "operation_conflict",
                details=ops_service.details_of(real)
                or [
                    ErrorDetail(
                        code="tool.unsupported_output",
                        message="the tool did not produce the expected versions or table",
                    )
                ],
            )
        try:
            stale: list[int] = []
            seq = 0
            if written:
                dt: DataTable = await _call(
                    store.restore_version, str(row.id), written[-1].to_version
                )
                stale = await _drop_redo_tail(db, row)
                for step_, desc, delta in zip(pipeline.steps, descs, written, strict=False):
                    row.seq_counter += 1
                    seq = row.seq_counter
                    op = Operation(
                        type=step_.type,
                        schema_version=step_.schema_version,
                        target=DataTableTarget(table_id=str(row.id), version=delta.from_version),
                        params=step_.params,
                        extra_targets=step_.extra_targets,
                    )
                    db.add(
                        HistoryRow(
                            document_id=row.id,
                            owner_id=owner_id,
                            seq=seq,
                            operation_json=op.model_dump(mode="json"),
                            delta_json=delta.model_dump(mode="json"),
                            label=desc.label,
                            undone=False,
                        )
                    )
                row.current_version = written[-1].to_version
                row.meta_json = _meta_at(row, dt)
            result_ref = str(seq)
            if created is not None:  # one transaction with the history entries above
                new_dt: DataTable = await _call(
                    store.restore_version, created.table_id, created.to_version
                )
                new_dt = table_service._canonical(
                    new_dt.model_copy(
                        update={"name": table_service.derived_name(new_dt.name, row.name)}
                    ),
                    row.workspace_id,
                    None,
                )
                await table_service._stage(db, owner_id, row.workspace_id, new_dt)
                result_ref = str(uuid.UUID(created.table_id))
            await table_service.require_room(db, st, owner_id)
            await db.commit()
        except BaseException:
            await db.rollback()
            for d in reversed(written):
                _quiet(store.discard_version, str(owner_id), str(row.id), d.to_version)
            if created is not None:
                _quiet(store.discard_table, str(owner_id), created.table_id)
            raise
        for v in stale:
            _quiet(store.discard_version, str(owner_id), str(row.id), v)
        return result_ref


async def _adopt_created_table(
    db: AsyncSession, st: Any, owner_id: uuid.UUID, row: DataTableRow, result: Any
) -> str:
    return await table_service.adopt_created_table(
        db,
        st,
        owner_id,
        workspace_id=row.workspace_id,
        source_name=row.name,
        source=None,
        result=result,
        source_table_id=row.id,
    )


def _discard(store: Any, owner_id: uuid.UUID, row: DataTableRow, result: Any) -> None:
    """Remove whatever a refused operation wrote."""
    d = result.delta
    if isinstance(d, TableVersionDelta):
        if uuid.UUID(d.table_id) == row.id:
            if d.to_version != row.current_version:
                _quiet(store.discard_version, str(owner_id), str(row.id), d.to_version)
        elif d.from_version == 0:
            _quiet(store.discard_table, str(owner_id), d.table_id)


def _quiet(fn: Any, *args: Any) -> None:
    try:
        fn(*args)
    except Exception:  # noqa: BLE001, S110 - cleanup is best effort
        pass


async def _drop_redo_tail(db: AsyncSession, row: DataTableRow) -> list[int]:
    """A new entry discards what was undone; returns the versions only those entries produced."""
    tail = list(
        (
            await db.execute(
                select(HistoryRow.delta_json).where(
                    HistoryRow.document_id == row.id, HistoryRow.undone.is_(True)
                )
            )
        ).scalars()
    )
    versions = [int(d["to_version"]) for d in tail if d.get("kind") == "table_version"]
    await db.execute(
        delete(HistoryRow).where(HistoryRow.document_id == row.id, HistoryRow.undone.is_(True))
    )
    return versions


async def step(
    db: AsyncSession,
    st: Any,
    owner_id: uuid.UUID,
    table_id: str,
    *,
    undo: bool,
    base_seq: int | None,
) -> TableChangedResult:
    row = await lock_table(db, owner_id, table_id)
    history_service.check_base(base_seq, await history_service.head_seq(db, row.id))
    stmt = select(HistoryRow).where(
        HistoryRow.document_id == row.id, HistoryRow.undone.is_(not undo)
    )
    stmt = stmt.order_by(HistoryRow.seq.desc() if undo else HistoryRow.seq).limit(1)
    h = (await db.execute(stmt)).scalar_one_or_none()
    if h is None:
        code = "history.nothing_to_undo" if undo else "history.nothing_to_redo"
        raise DomainError("operation_conflict", details=[ErrorDetail(code=code, message=code)])
    delta = TableVersionDelta.model_validate(h.delta_json)
    target = delta.from_version if undo else delta.to_version
    store = table_service.store_for(st, owner_id)
    dt: DataTable = await _call(store.restore_version, str(row.id), target)  # pointer swap
    row.current_version = target
    row.meta_json = _meta_at(row, dt)
    h.undone = undo
    await db.commit()
    await db.refresh(h)
    return TableChangedResult(
        history_entry=history_service.entry_out(h), table=table_service.table_out(row)
    )


async def entries(
    db: AsyncSession, owner_id: uuid.UUID, table_id: str, cursor: int | None, limit: int
) -> tuple[list[HistoryEntry], str | None]:
    row = await get_owned(db, DataTableRow, owner_id, table_id)
    return await history_service.list_entries(db, row.id, cursor, limit)
