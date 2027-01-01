"""Named versions of a workbook's history and the change log of a cell (0.13.0).

A version names a history position (`seq`). Going back to it is a NEW history entry that sets
the touched cells to what they held at that moment, so it can be undone like any other step and
nothing is rewritten. It is possible while the moment is still on the current branch of the history
and every step since then only changed cells of one sheet; otherwise the answer says why (the steps
in between stay reachable with Undo).
"""

from __future__ import annotations

import uuid

from gridora_contracts.models import (
    Cell,
    CellChange,
    CellHistory,
    CellPatchDelta,
    CellsChangedResult,
    ErrorDetail,
    Operation,
    PageItemsDelta,
    Range,
    SheetRangeTarget,
    StyleInfo,
    VersionMark,
)
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..composition.wiring import Services
from ..core.errors import DomainError
from ..db.models import HistoryRow, VersionMarkRow, WorkbookRow
from ..db.repos.owned import parse_id
from . import history as history_service
from .history import (
    DELTA,
    _cells_of,
    _engine_delta,
    commit_or_drop,
    ensure_room,
    entry_out,
    record_entry,
)
from .working_copies import Entry, WorkingCopies

MAX_MARKS = 200
SCAN_LIMIT = 2000  # newest history entries looked at for a cell's change log
MAX_CHANGES = 100


def _conflict(code: str) -> DomainError:
    return DomainError("operation_conflict", details=[ErrorDetail(code=code, message=code)])


async def _reachable(db: AsyncSession, doc_id: uuid.UUID, seqs: list[int]) -> set[int]:
    wanted = [s for s in seqs if s > 0]
    if not wanted:
        return set(seqs)
    found = set(
        (
            await db.execute(
                select(HistoryRow.seq).where(
                    HistoryRow.document_id == doc_id, HistoryRow.seq.in_(wanted)
                )
            )
        )
        .scalars()
        .all()
    )
    return found | ({0} if 0 in seqs else set())


def _out(m: VersionMarkRow, ok: bool) -> VersionMark:
    return VersionMark(id=str(m.id), name=m.name, seq=m.seq, created_at=m.created_at, reachable=ok)


async def create_mark(db: AsyncSession, row: WorkbookRow, name: str) -> VersionMark:
    count = (
        await db.execute(
            select(func.count())
            .select_from(VersionMarkRow)
            .where(VersionMarkRow.document_id == row.id)
        )
    ).scalar_one()
    if count >= MAX_MARKS:
        raise DomainError(
            "validation_failed",
            details=[ErrorDetail(code="version.too_many", message="too many versions")],
        )
    head = await history_service.head_seq(db, row.id)
    mark = VersionMarkRow(document_id=row.id, owner_id=row.owner_id, name=name.strip(), seq=head)
    db.add(mark)
    await db.flush()
    await db.refresh(mark)
    await db.commit()
    return _out(mark, True)


async def list_marks(db: AsyncSession, row: WorkbookRow) -> list[VersionMark]:
    marks = (
        (
            await db.execute(
                select(VersionMarkRow)
                .where(VersionMarkRow.document_id == row.id)
                .order_by(VersionMarkRow.seq.desc(), VersionMarkRow.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    ok = await _reachable(db, row.id, [m.seq for m in marks])
    return [_out(m, m.seq in ok) for m in marks]


async def delete_mark(db: AsyncSession, row: WorkbookRow, raw_id: str) -> None:
    mid = parse_id(raw_id)
    res = await db.execute(
        delete(VersionMarkRow).where(VersionMarkRow.id == mid, VersionMarkRow.document_id == row.id)
    )
    if res.rowcount == 0:  # type: ignore[attr-defined]
        raise DomainError("not_found")
    await db.commit()


async def restore(
    db: AsyncSession,
    services: Services,
    copies: WorkingCopies,
    row: WorkbookRow,
    entry: Entry,
    raw_id: str,
    base_seq: int,
) -> CellsChangedResult:
    mark = (
        await db.execute(
            select(VersionMarkRow).where(
                VersionMarkRow.id == parse_id(raw_id), VersionMarkRow.document_id == row.id
            )
        )
    ).scalar_one_or_none()
    if mark is None:
        raise DomainError("not_found")
    head = await history_service.head_seq(db, row.id)
    history_service.check_base(base_seq, head)
    if mark.seq == head:
        raise _conflict("version.same")
    if mark.seq > head:
        raise _conflict("version.newer")
    if mark.seq not in await _reachable(db, row.id, [mark.seq]):
        raise _conflict("version.unreachable")
    rows = (
        (
            await db.execute(
                select(HistoryRow)
                .where(
                    HistoryRow.document_id == row.id,
                    HistoryRow.undone.is_(False),
                    HistoryRow.seq > mark.seq,
                )
                .order_by(HistoryRow.seq)
            )
        )
        .scalars()
        .all()
    )
    first_before: dict[tuple[int, int], Cell] = {}
    last_after: dict[tuple[int, int], Cell] = {}
    styles: dict[int, StyleInfo] = {}
    sheets: set[str] = set()
    for h in rows:
        d = DELTA.validate_python(h.delta_json)
        if isinstance(d, PageItemsDelta):  # a version restores cells; drawings stay as they are
            continue
        if not isinstance(d, CellPatchDelta) or d.merges_removed or d.merges_added or d.others:
            raise _conflict("version.not_restorable")
        sheets.add(d.sheet_id)
        for c in d.before:
            first_before.setdefault((c.r, c.c), c)
        for c in d.after:
            last_after[(c.r, c.c)] = c
        for st in d.styles:
            styles[st.id] = st
    if len(sheets) != 1:
        raise _conflict("version.not_restorable" if sheets else "version.same")
    sheet_id = next(iter(sheets))
    back = [first_before[k] for k in sorted(first_before) if last_after.get(k) != first_before[k]]
    now = [last_after[k] for k in sorted(first_before) if last_after.get(k) != first_before[k]]
    if not back:
        raise _conflict("version.same")
    delta = CellPatchDelta(sheet_id=sheet_id, before=now, after=back, styles=list(styles.values()))
    await ensure_room(db, row)
    await copies.call(
        entry, services.engine.apply_delta, entry.handle, _engine_delta(delta, entry), inverse=False
    )
    op = Operation(
        type="restore_version",
        target=SheetRangeTarget(
            range=Range(
                sheet_id=sheet_id,
                r0=min(c.r for c in back),
                c0=min(c.c for c in back),
                r1=max(c.r for c in back),
                c1=max(c.c for c in back),
            )
        ),
        params={"name": mark.name, "seq": mark.seq},
    )
    h = await record_entry(db, copies, row, op, delta, "history.restore_version")
    await commit_or_drop(db, copies, row.id)
    return CellsChangedResult(
        history_entry=entry_out(h), sheet_id=sheet_id, cells=_cells_of(delta, after=True), others=[]
    )


async def cell_history(
    db: AsyncSession, row: WorkbookRow, sheet_id: str, r: int, c: int
) -> CellHistory:
    rows = (
        await db.execute(
            select(
                HistoryRow.seq,
                HistoryRow.label,
                HistoryRow.created_at,
                HistoryRow.undone,
                HistoryRow.delta_json,
            )
            .where(HistoryRow.document_id == row.id, HistoryRow.discarded.is_(False))
            .order_by(HistoryRow.seq.desc())
            .limit(SCAN_LIMIT + 1)
        )
    ).all()
    out = CellHistory(sheet_id=sheet_id, r=r, c=c, truncated=len(rows) > SCAN_LIMIT)
    for seq, label, created, undone, dj in rows[:SCAN_LIMIT]:
        if dj.get("kind") != "cell_patch" or dj.get("sheet_id") != sheet_id:
            continue
        before = next(
            (x for x in dj.get("before", []) if x.get("r") == r and x.get("c") == c), None
        )
        after = next((x for x in dj.get("after", []) if x.get("r") == r and x.get("c") == c), None)
        if before is None and after is None:
            continue
        out.changes.append(
            CellChange(
                seq=int(seq),
                label=label,
                created_at=created,
                undone=bool(undone),
                before=Cell.model_validate(before) if before else None,
                after=Cell.model_validate(after) if after else None,
            )
        )
        if len(out.changes) >= MAX_CHANGES:
            out.truncated = True
            break
    return out


__all__ = ["create_mark", "list_marks", "delete_mark", "restore", "cell_history"]
