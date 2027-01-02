"""Cell edits, undo/redo and replay (docs/DATA_MODEL.md section 6).

Invariants:
- Every mutation runs inside one DB transaction that holds a row lock on the workbook, so two
  requests (or tabs, or processes) never interleave, and `base_seq` is checked under the lock.
- `seq` is issued from a counter that never goes backwards; a stale client can never mistake a
  different entry for the one it saw. The HEAD is the highest seq among entries that are not undone.
- Active entries are a prefix of the stack, undone entries its tail; a new edit discards the tail
  (entries the stored file holds are kept, marked `discarded`, until the next save).
- If anything fails after the engine already changed, the working copy is DROPPED: it is rebuilt
  from the stored file plus the committed history on next use: memory never disagrees with the DB.
- Deltas carry the PUBLIC sheet ids (what clients and URLs use); they are translated to the engine's
  ids when applied (Entry.sheet_map).
"""

from __future__ import annotations

import uuid
from typing import Any, cast

from gridora_contracts.models import (
    Cell,
    CellEdit,
    CellEditRequest,
    CellPatchDelta,
    CellsChangedResult,
    Delta,
    ErrorDetail,
    FormatRequest,
    HistoryEntry,
    MergeRequest,
    Operation,
    PageItemsDelta,
    PasteFormatRequest,
    Range,
    SheetCells,
    SheetOpRequest,
    SheetRangeTarget,
    SheetStructureDelta,
    StructureRequest,
    UnmergeRequest,
    Workbook,
)
from gridora_contracts.protocols import MergeEngine, MergeMakerEngine, StructureEngine
from pydantic import TypeAdapter
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from ..composition.wiring import Services
from ..core.errors import DomainError
from ..db.models import HistoryRow, WorkbookRow
from ..db.repos.owned import parse_id
from . import chart_moves, page_items, row_moves
from . import price_links as price_link_service
from . import sheet_list as sheet_list_service
from .working_copies import Entry, WorkingCopies

DELTA = TypeAdapter(Delta)
MAX_EDITS_PER_REQUEST = 50_000
MAX_HISTORY_ENTRIES = 5_000  # per workbook; bounds DB size and replay time
HISTORY_TRIM = 500  # how many of the oldest saved entries are dropped when the history is full


# ------------------------------------------------------------------ sheet ids ----
def delta_with_sheet(delta: Delta, mapping: dict[str, str]) -> Delta:
    """Rewrite the sheet id of a delta through `mapping` (public->engine or engine->public)."""
    sid = getattr(delta, "sheet_id", None)
    if isinstance(sid, str) and sid in mapping:
        delta = delta.model_copy(update={"sheet_id": mapping[sid]})
    if isinstance(delta, SheetStructureDelta) and delta.change.get("lost"):
        # a deleted sheet's change also names the sheets whose formulas became #REF!
        change = dict(delta.change)
        change["lost"] = [
            {**x, "sheet": mapping.get(x["sheet"], x["sheet"])} for x in change["lost"]
        ]
        delta = delta.model_copy(update={"change": change})
    if isinstance(delta, SheetStructureDelta) and delta.change.get("source") in mapping:
        # a sheet copy names the sheet it was made from
        source = mapping[delta.change["source"]]
        delta = delta.model_copy(update={"change": {**delta.change, "source": source}})
    return delta


def _engine_delta(delta: Delta, entry: Entry) -> Delta:
    return delta_with_sheet(delta, entry.sheet_map)


def _public_delta(delta: Delta, entry: Entry) -> Delta:
    return delta_with_sheet(delta, {eng: pub for pub, eng in entry.sheet_map.items()})


# ----------------------------------------------------------------- DB helpers ----
async def lock_workbook(db: AsyncSession, owner_id: uuid.UUID, raw_id: str) -> WorkbookRow:
    row = (
        await db.execute(
            select(WorkbookRow)
            .where(WorkbookRow.id == parse_id(raw_id), WorkbookRow.owner_id == owner_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if row is None:
        raise DomainError("not_found")
    return row


async def head_seq(db: AsyncSession, doc_id: uuid.UUID) -> int:
    v = (
        await db.execute(
            select(func.max(HistoryRow.seq)).where(
                HistoryRow.document_id == doc_id, HistoryRow.undone.is_(False)
            )
        )
    ).scalar_one()
    return int(v or 0)


async def replay_steps(db: AsyncSession, row: WorkbookRow) -> list[tuple[Delta, bool]]:
    """What turns the stored file into the current workbook, as (delta, inverse) in order: first
    take back what the file holds but is no longer active (newest first), then apply what is
    active but not in the file (oldest first)."""
    rows = (
        await db.execute(
            select(HistoryRow.delta_json, HistoryRow.undone, HistoryRow.in_file)
            .where(HistoryRow.document_id == row.id, HistoryRow.in_file == HistoryRow.undone)
            .order_by(HistoryRow.seq)
        )
    ).all()
    back = [(DELTA.validate_python(d), True) for d, _u, in_file in reversed(rows) if in_file]
    forward = [(DELTA.validate_python(d), False) for d, _u, in_file in rows if not in_file]
    return back + forward


async def mark_saved(db: AsyncSession, row: WorkbookRow) -> None:
    """The stored file was just written from the current workbook."""
    row.last_saved_seq = await head_seq(db, row.id)
    # what was replaced by newer edits is in no file any more
    await db.execute(
        delete(HistoryRow).where(HistoryRow.document_id == row.id, HistoryRow.discarded.is_(True))
    )
    await db.execute(
        update(HistoryRow)
        .where(HistoryRow.document_id == row.id)
        .values(in_file=HistoryRow.undone.is_(False))
    )


def check_base(base_seq: int | None, head: int) -> None:
    if base_seq is not None and base_seq != head:
        raise DomainError(
            "version_conflict",
            details=[
                ErrorDetail(
                    code="history.stale", path="/base_seq", message=f"the current head is {head}"
                )
            ],
        )


def entry_out(h: HistoryRow) -> HistoryEntry:
    return HistoryEntry(
        id=str(h.id),
        document_id=str(h.document_id),
        seq=h.seq,
        operation=Operation.model_validate(h.operation_json),
        delta=DELTA.validate_python(h.delta_json),
        label=h.label,
        created_at=h.created_at,
        undone=h.undone,
    )


def _cells_of(delta: Delta, *, after: bool) -> list[Cell]:
    if isinstance(delta, CellPatchDelta):
        return list(delta.after if after else delta.before)
    return []


def others_of(delta: Delta, *, after: bool = True) -> list[SheetCells]:
    """Cells of other sheets changed by cross-sheet recalculation (contract 0.5.0)."""
    if not isinstance(delta, CellPatchDelta):
        return []
    return [
        SheetCells(sheet_id=o.sheet_id, cells=list(o.after if after else o.before))
        for o in delta.others
    ]


def _sheet_of(delta: Delta, fallback: str) -> str:
    sid = getattr(delta, "sheet_id", None)
    return sid if isinstance(sid, str) else fallback


async def commit_or_drop(
    db: AsyncSession, copies: WorkingCopies, doc_id: uuid.UUID, ok_after_engine: bool = True
) -> None:
    try:
        await db.commit()
    except BaseException:
        copies.drop(str(doc_id))  # the engine already changed; rebuild from committed state
        raise


# ----------------------------------------------------------------------- edit ----
async def ensure_room(db: AsyncSession, row: WorkbookRow, new: int = 1) -> None:
    """Make room for `new` more entries. At the limit the OLDEST entries already part of the
    saved file are dropped (less undo depth, nothing lost). Only unsaved entries are needed to
    rebuild the workbook, so the request is refused only when all of them are unsaved; saving then
    frees the history. The caller's transaction commits or rolls back the trim with the edit."""
    total = (
        await db.execute(
            select(func.count()).select_from(HistoryRow).where(HistoryRow.document_id == row.id)
        )
    ).scalar_one()
    if total + new <= MAX_HISTORY_ENTRIES:
        return
    oldest_saved = (
        select(HistoryRow.id)
        .where(
            HistoryRow.document_id == row.id,
            HistoryRow.undone.is_(False),
            HistoryRow.in_file.is_(True),
        )
        .order_by(HistoryRow.seq)
        .limit(
            total + new - 1 - MAX_HISTORY_ENTRIES
            + max(1, min(HISTORY_TRIM, MAX_HISTORY_ENTRIES // 2))
        )
    )
    dropped = (
        await db.execute(
            delete(HistoryRow).where(HistoryRow.id.in_(oldest_saved)).returning(HistoryRow.id)
        )
    ).all()
    if total - len(dropped) + new > MAX_HISTORY_ENTRIES:
        raise DomainError(
            "operation_conflict",
            "The undo history is full.",
            details=[
                ErrorDetail(code="history.full", message="save the workbook to start a new history")
            ],
        )


async def check_capacity(db: AsyncSession, row: WorkbookRow, base_seq: int | None) -> None:
    """The edit is based on the current history head and the history still has room."""
    head = await head_seq(db, row.id)
    check_base(base_seq, head)
    await ensure_room(db, row)


async def apply_edits(
    db: AsyncSession,
    services: Services,
    copies: WorkingCopies,
    row: WorkbookRow,
    entry: Entry,
    sheet_id: str,
    req: CellEditRequest,
) -> CellsChangedResult:
    if not req.edits:
        raise DomainError(
            "validation_failed",
            details=[ErrorDetail(code="edits.empty", path="/edits", message="no edits given")],
        )
    if len(req.edits) > MAX_EDITS_PER_REQUEST:
        raise DomainError(
            "validation_failed",
            details=[
                ErrorDetail(
                    code="edits.too_many",
                    path="/edits",
                    message=f"at most {MAX_EDITS_PER_REQUEST} edits per request",
                )
            ],
        )
    await check_capacity(db, row, req.base_seq)

    engine_sheet = entry.to_engine(sheet_id)
    try:
        engine_delta = await copies.call(
            entry, services.engine.apply_cell_edits, entry.handle, engine_sheet, list(req.edits)
        )
    except BaseException:
        raise  # the engine's edits are atomic: nothing changed
    delta = _public_delta(engine_delta, entry)

    r_hi = max(e.r for e in req.edits)
    c_hi = max(e.c for e in req.edits)
    op = Operation(
        type="cell_edit",
        target=SheetRangeTarget(
            range=Range(
                sheet_id=sheet_id,
                r0=min(e.r for e in req.edits),
                c0=min(e.c for e in req.edits),
                r1=r_hi,
                c1=c_hi,
            )
        ),
        params={"count": len(req.edits)},
    )
    h = await record_entry(db, copies, row, op, delta, "history.cell_edit")
    grow_dimensions(row, sheet_id, r_hi + 1, c_hi + 1)
    await commit_or_drop(db, copies, row.id)
    return CellsChangedResult(
        history_entry=entry_out(h),
        sheet_id=sheet_id,
        cells=_cells_of(delta, after=True),
        others=others_of(delta),
    )


def _check_parts(parts: list[tuple[Range, Any]], sheet_id: str) -> None:
    """Every range is on this sheet and no two overlap (so that undo restores each cell once)."""
    seen: list[Range] = []
    for rg, _ in parts:
        if rg.sheet_id != sheet_id:
            raise DomainError("validation_failed", "The range must be on this sheet.")
        for o in seen:
            if rg.r0 <= o.r1 and o.r0 <= rg.r1 and rg.c0 <= o.c1 and o.c0 <= rg.c1:
                raise DomainError("validation_failed", "The ranges must not overlap.")
        seen.append(rg)


def _join_patches(deltas: list[Any]) -> Any:
    """Several cell patches of one sheet as a single one (their cells are disjoint)."""
    first = deltas[0]
    if len(deltas) == 1:
        return first
    styles = {s.id: s for d in deltas for s in d.styles}
    return first.model_copy(
        update={
            "before": [c for d in deltas for c in d.before],
            "after": [c for d in deltas for c in d.after],
            "styles": [styles[k] for k in sorted(styles)],
        }
    )


async def apply_format(
    db: AsyncSession,
    services: Services,
    copies: WorkingCopies,
    row: WorkbookRow,
    entry: Entry,
    sheet_id: str,
    req: FormatRequest,
) -> CellsChangedResult:
    """Change the look of a range: one history entry; cells come back with their new format ids."""
    await check_capacity(db, row, req.base_seq)
    eng_sheet = entry.to_engine(sheet_id)
    parts = [(req.range, req.change), *((x.range, x.change) for x in req.extra)]
    _check_parts(parts, sheet_id)
    deltas = []
    try:
        for rg, ch in parts:
            deltas.append(
                await copies.call(
                    entry,
                    cast(Any, services.engine).format_cells,
                    entry.handle,
                    rg.model_copy(update={"sheet_id": eng_sheet}),
                    ch.model_dump(exclude_unset=True),
                )
            )
    except BaseException:
        if deltas:  # an earlier part is already on the working copy: rebuild it from what is saved
            copies.drop(str(row.id))
        raise
    engine_delta = _join_patches(deltas)
    change = req.change.model_dump(exclude_unset=True)
    delta = _public_delta(engine_delta, entry)
    op = Operation(
        type="format_cells",
        target=SheetRangeTarget(range=req.range),
        params={"properties": sorted(change), "extra_ranges": len(req.extra)},
    )
    h = await record_entry(db, copies, row, op, delta, "history.format_cells")
    await commit_or_drop(db, copies, row.id)
    return CellsChangedResult(
        history_entry=entry_out(h), sheet_id=sheet_id, cells=_cells_of(delta, after=True), others=[]
    )


async def apply_paste_format(
    db: AsyncSession,
    services: Services,
    copies: WorkingCopies,
    row: WorkbookRow,
    entry: Entry,
    sheet_id: str,
    req: PasteFormatRequest,
) -> CellsChangedResult:
    """Copy the look of one range onto another, cell by cell: one history entry."""
    await check_capacity(db, row, req.base_seq)
    eng_sheet = entry.to_engine(sheet_id)
    engine_delta = await copies.call(
        entry,
        cast(Any, services.engine).paste_formats,
        entry.handle,
        req.source.model_copy(update={"sheet_id": entry.to_engine(req.source.sheet_id)}),
        req.target.model_copy(update={"sheet_id": eng_sheet}),
    )
    delta = _public_delta(engine_delta, entry)
    op = Operation(
        type="format_cells",
        target=SheetRangeTarget(range=req.target),
        params={"properties": ["paste_format"], "extra_ranges": 0},
    )
    h = await record_entry(db, copies, row, op, delta, "history.format_cells")
    await commit_or_drop(db, copies, row.id)
    return CellsChangedResult(
        history_entry=entry_out(h), sheet_id=sheet_id, cells=_cells_of(delta, after=True), others=[]
    )


async def apply_merge(
    db: AsyncSession,
    services: Services,
    copies: WorkingCopies,
    row: WorkbookRow,
    entry: Entry,
    sheet_id: str,
    req: MergeRequest,
) -> CellsChangedResult:
    """Merge a range into one cell (the top-left value stays); one history entry, one undo.

    Refused (409 `merge.would_clear`) while other cells hold values and `confirm_clear` is off."""
    await check_capacity(db, row, req.base_seq)
    engine_delta = await copies.call(
        entry,
        cast(MergeMakerEngine, services.engine).merge_cells,
        entry.handle,
        entry.to_engine(sheet_id),
        req.range.model_copy(update={"sheet_id": entry.to_engine(sheet_id)}),
        req.confirm_clear,
    )
    delta = _public_delta(engine_delta, entry)
    op = Operation(
        type="merge",
        target=SheetRangeTarget(range=req.range.model_copy(update={"sheet_id": sheet_id})),
        params={"cleared": len(cast(CellPatchDelta, delta).before)},
    )
    h = await record_entry(db, copies, row, op, delta, "history.merge")
    await commit_or_drop(db, copies, row.id)
    return CellsChangedResult(
        history_entry=entry_out(h), sheet_id=sheet_id, cells=_cells_of(delta, after=True), others=[]
    )


async def apply_unmerge(
    db: AsyncSession,
    services: Services,
    copies: WorkingCopies,
    row: WorkbookRow,
    entry: Entry,
    sheet_id: str,
    req: UnmergeRequest,
) -> CellsChangedResult:
    """Remove merged ranges, copying each top-left value into the cells they covered.
    One history entry: one undo gives the merges and the empty cells back."""
    await check_capacity(db, row, req.base_seq)
    ranges = (
        [r.model_copy(update={"sheet_id": entry.to_engine(sheet_id)}) for r in req.ranges]
        if req.ranges is not None
        else None
    )
    engine_delta = await copies.call(
        entry,
        cast(MergeEngine, services.engine).unmerge,
        entry.handle,
        entry.to_engine(sheet_id),
        ranges,
        req.fill,
    )
    delta = _public_delta(engine_delta, entry)
    merges = cast(CellPatchDelta, delta).merges_removed
    box = Range(
        sheet_id=sheet_id,
        r0=min((m[0] for m in merges), default=0),
        c0=min((m[1] for m in merges), default=0),
        r1=max((m[2] for m in merges), default=0),
        c1=max((m[3] for m in merges), default=0),
    )
    op = Operation(
        type="unmerge",
        target=SheetRangeTarget(range=box),
        params={"merges": len(merges), "fill": req.fill},
    )
    h = await record_entry(db, copies, row, op, delta, "history.unmerge")
    await commit_or_drop(db, copies, row.id)
    return CellsChangedResult(
        history_entry=entry_out(h), sheet_id=sheet_id, cells=_cells_of(delta, after=True), others=[]
    )


async def record_entry(
    db: AsyncSession,
    copies: WorkingCopies,
    row: WorkbookRow,
    op: Operation,
    delta: Delta,
    label: str,
) -> HistoryRow:
    """Add one history entry (discarding the redo tail); the caller commits via _commit_or_drop.
    The engine has ALREADY changed: if the bookkeeping fails, the working copy is dropped."""
    try:
        redo_tail = (HistoryRow.document_id == row.id, HistoryRow.undone.is_(True))
        await db.execute(delete(HistoryRow).where(*redo_tail, HistoryRow.in_file.is_(False)))
        await db.execute(update(HistoryRow).where(*redo_tail).values(discarded=True))
        row.seq_counter += 1
        h = HistoryRow(
            document_id=row.id,
            owner_id=row.owner_id,
            seq=row.seq_counter,
            operation_json=op.model_dump(mode="json"),
            delta_json=delta.model_dump(mode="json"),
            label=label,
            undone=False,
        )
        db.add(h)
        await db.flush()
        await db.refresh(h)
    except BaseException:
        copies.drop(str(row.id))
        raise
    return h


def adjust_dimensions(row: WorkbookRow, delta: Delta, *, undo: bool) -> None:
    """Row/column counts follow an insert or delete; the sheet list follows a sheet change."""
    if isinstance(delta, SheetStructureDelta) and delta.change.get("type") == "sheet_op":
        sheet_list_service.follow(row, delta, undo=undo)
        return
    if isinstance(delta, CellPatchDelta) and delta.sidecars:
        row_moves.replay(row, delta.sidecars, undo=undo)
    if not isinstance(delta, SheetStructureDelta) or delta.change.get("type") != "axis_shift":
        return
    ch = delta.change
    n = int(ch["count"]) * (1 if (ch["op"] == "insert") != undo else -1)
    key = "row_count" if ch["axis"] == "row" else "col_count"
    meta: dict[str, Any] = dict(row.meta_json)
    sheets = [dict(x) for x in meta.get("sheets", [])]
    for x in sheets:
        if x["id"] == delta.sheet_id:
            x[key] = max(int(x[key]) + n, 0)
    meta["sheets"] = sheets
    row.meta_json = meta
    price_link_service.shift(
        row, delta.sheet_id, ch["axis"], ch["op"], int(ch["at"]), int(ch["count"]), undo=undo
    )
    if undo and ch.get("sidecars"):
        price_link_service.restore(row, ch["sidecars"])


async def apply_structure(
    db: AsyncSession,
    services: Services,
    copies: WorkingCopies,
    row: WorkbookRow,
    entry: Entry,
    sheet_id: str,
    req: StructureRequest,
) -> CellsChangedResult:
    """Insert or delete rows/columns: one history entry. The whole sheet moves, so the answer
    carries no cells: the client sees a non-cell_patch delta and reloads the sheet."""
    head = await head_seq(db, row.id)
    check_base(req.base_seq, head)
    await ensure_room(db, row)
    change = {
        "type": "axis_shift",
        "sheet_id": entry.to_engine(sheet_id),
        "axis": req.axis,
        "op": req.op,
        "at": req.at,
        "count": req.count,
    }
    engine_delta = await copies.call(
        entry, cast(StructureEngine, services.engine).apply_structure_change, entry.handle, change
    )
    delta = _public_delta(engine_delta, entry)
    if req.axis == "row":
        rng = Range(sheet_id=sheet_id, r0=req.at, c0=0, r1=req.at + req.count - 1, c1=0)
    else:
        rng = Range(sheet_id=sheet_id, r0=0, c0=req.at, r1=0, c1=req.at + req.count - 1)
    op = Operation(
        type="structure_change",
        target=SheetRangeTarget(range=rng),
        params={"axis": req.axis, "op": req.op, "at": req.at, "count": req.count},
    )
    # what beside the sheet would not come back by shifting back: kept for an exact undo
    change = cast(SheetStructureDelta, delta).change
    kept = price_link_service.lossy(row, sheet_id, req.axis, req.op, req.at, req.count)
    charts = await chart_moves.shift(
        db, row, sheet_id, req.axis, req.op, req.at, req.count
    )
    delta = delta.model_copy(update={"change": {**change, "sidecars": kept, "charts": charts}})
    h = await record_entry(db, copies, row, op, delta, f"history.{req.op}_{req.axis}s")
    adjust_dimensions(row, delta, undo=False)
    await commit_or_drop(db, copies, row.id)
    return CellsChangedResult(history_entry=entry_out(h), sheet_id=sheet_id, cells=[])


async def apply_sheet_op(
    db: AsyncSession,
    services: Services,
    copies: WorkingCopies,
    row: WorkbookRow,
    entry: Entry,
    req: SheetOpRequest,
) -> CellsChangedResult:
    """Add, rename, show/hide, move or delete a sheet: one history entry, undoable."""
    head = await head_seq(db, row.id)
    check_base(req.base_seq, head)
    await ensure_room(db, row)
    public_ids = {s.id for s in sheet_list_service.sheets_of(row)}
    if req.op != "add" and (req.sheet_id is None or req.sheet_id not in public_ids):
        raise DomainError("not_found")
    change: dict[str, Any] = {"type": "sheet_op", "op": req.op}
    if req.sheet_id is not None:
        change["sheet_id"] = entry.to_engine(req.sheet_id)
    if req.op in ("rename", "add", "copy"):
        change["name"] = req.name or ""
    if req.op == "visible":
        change["visible"] = req.visible or ""
    if req.op == "move":
        change["to"] = req.to
    if req.op in ("add", "copy"):
        change["at"] = req.to
    engine_delta = await copies.call(
        entry, cast(StructureEngine, services.engine).apply_structure_change, entry.handle, change
    )
    delta = _public_delta(engine_delta, entry)
    sid = _sheet_of(delta, req.sheet_id or "")
    op = Operation(
        type="structure_change",
        target=SheetRangeTarget(range=Range(sheet_id=sid, r0=0, c0=0, r1=0, c1=0)),
        params={"sheet_op": req.op},
    )
    if req.op == "copy" and req.sheet_id is not None:
        change = cast(SheetStructureDelta, delta).change
        made = await chart_moves.copy_sheet(db, row, req.sheet_id, sid)
        delta = delta.model_copy(update={"change": {**change, "charts_added": made}})
    h = await record_entry(db, copies, row, op, delta, f"history.sheet_{req.op}")
    adjust_dimensions(row, delta, undo=False)
    await commit_or_drop(db, copies, row.id)
    return CellsChangedResult(history_entry=entry_out(h), sheet_id=sid, cells=[])


def grow_dimensions(row: WorkbookRow, sheet_id: str, rows: int, cols: int) -> None:
    """Sheet dimensions only grow in v1 (an edit past the end; undo does not shrink)."""
    meta: dict[str, Any] = dict(row.meta_json)
    sheets = [dict(s) for s in meta.get("sheets", [])]
    for s in sheets:
        if s["id"] == sheet_id:
            s["row_count"] = max(int(s["row_count"]), rows)
            s["col_count"] = max(int(s["col_count"]), cols)
    meta["sheets"] = sheets
    row.meta_json = meta  # reassign: SQLAlchemy does not see in-place JSON mutation


async def apply_page_items(
    db: AsyncSession,
    copies: WorkingCopies,
    row: WorkbookRow,
    sheet_id: str,
    what: page_items.Kind,
    items: list[dict[str, Any]],
    base_seq: int | None,
) -> HistoryEntry | None:
    """Replace the sheet's shapes, text boxes or sparklines: one history entry (none if nothing
    differs). The caller commits."""
    delta = page_items.diff(sheet_id, what, page_items.stored(row, what, sheet_id), items)
    if delta is None:
        return None
    await check_capacity(db, row, base_seq)
    op = Operation(
        type="page_items",
        target=SheetRangeTarget(range=Range(sheet_id=sheet_id, r0=0, c0=0, r1=0, c1=0)),
        params={"what": what},
    )
    h = await record_entry(db, copies, row, op, delta, f"history.{what}")
    page_items.put(row, what, sheet_id, items)
    return entry_out(h)


# ------------------------------------------------------------------ undo/redo ----
async def _step(
    db: AsyncSession,
    services: Services,
    copies: WorkingCopies,
    row: WorkbookRow,
    entry: Entry,
    *,
    undo: bool,
    base_seq: int | None,
) -> CellsChangedResult:
    head = await head_seq(db, row.id)
    check_base(base_seq, head)
    if undo:
        stmt = (
            select(HistoryRow)
            .where(HistoryRow.document_id == row.id, HistoryRow.undone.is_(False))
            .order_by(HistoryRow.seq.desc())
            .limit(1)
        )
    else:
        stmt = (
            select(HistoryRow)
            .where(
                HistoryRow.document_id == row.id,
                HistoryRow.undone.is_(True),
                HistoryRow.discarded.is_(False),
            )
            .order_by(HistoryRow.seq)
            .limit(1)
        )
    h = (await db.execute(stmt)).scalar_one_or_none()
    if h is None:
        code = "history.nothing_to_undo" if undo else "history.nothing_to_redo"
        raise DomainError("operation_conflict", details=[ErrorDetail(code=code, message=code)])
    delta = DELTA.validate_python(h.delta_json)
    if not isinstance(delta, PageItemsDelta):  # those live beside the workbook, not in it
        await copies.call(
            entry,
            services.engine.apply_delta,
            entry.handle,
            _engine_delta(delta, entry),
            inverse=undo,
        )
    try:
        if isinstance(delta, PageItemsDelta):
            page_items.apply(row, delta, undo=undo)
        adjust_dimensions(row, delta, undo=undo)
        if isinstance(delta, SheetStructureDelta) and delta.change.get("charts"):
            await chart_moves.replay(db, delta.change["charts"], undo=undo)
        if isinstance(delta, SheetStructureDelta) and delta.change.get("charts_added"):
            made = delta.change["charts_added"]
            await (chart_moves.remove(db, made) if undo else chart_moves.add(db, row, made))
        h.undone = undo
        await db.flush()
        await db.refresh(h)
    except BaseException:
        copies.drop(str(row.id))
        raise
    await commit_or_drop(db, copies, row.id)
    sheet = _sheet_of(delta, next(iter(entry.sheet_map), ""))
    return CellsChangedResult(
        history_entry=entry_out(h),
        sheet_id=sheet,
        cells=_cells_of(delta, after=not undo),
        others=others_of(delta, after=not undo),
    )


async def undo(
    db: AsyncSession,
    services: Services,
    copies: WorkingCopies,
    row: WorkbookRow,
    entry: Entry,
    base_seq: int | None,
) -> CellsChangedResult:
    return await _step(db, services, copies, row, entry, undo=True, base_seq=base_seq)


async def redo(
    db: AsyncSession,
    services: Services,
    copies: WorkingCopies,
    row: WorkbookRow,
    entry: Entry,
    base_seq: int | None,
) -> CellsChangedResult:
    return await _step(db, services, copies, row, entry, undo=False, base_seq=base_seq)


# --------------------------------------------------------------------- listing ----
async def list_entries(
    db: AsyncSession, doc_id: uuid.UUID, cursor: int | None, limit: int
) -> tuple[list[HistoryEntry], str | None]:
    stmt = select(HistoryRow).where(
        HistoryRow.document_id == doc_id, HistoryRow.discarded.is_(False)
    )
    if cursor is not None:
        stmt = stmt.where(HistoryRow.seq < cursor)
    rows = (await db.execute(stmt.order_by(HistoryRow.seq.desc()).limit(limit + 1))).scalars().all()
    more = len(rows) > limit
    page = rows[:limit]
    return [entry_out(h) for h in page], (str(page[-1].seq) if more and page else None)


# What lives in the row's metadata beside the workbook itself (views, links, objects on the sheet).
SIDECARS = ("filters", "price_links", "text_boxes", "sparklines", "shapes", "pivots", "file_sheets")


def meta_workbook(row: WorkbookRow) -> Workbook:
    return Workbook.model_validate(
        {k: v for k, v in row.meta_json.items() if k not in SIDECARS}
    )  # views and price links are kept beside it


_ = CellEdit  # (re-exported type used by routers)
