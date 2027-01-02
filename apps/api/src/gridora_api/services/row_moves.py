"""Price links and sparklines follow their row through a sort or a duplicate removal.

They are anchored to a cell, not to the data in it. The rows of the range are remembered before the
operation; the cells the operation changed tell which row went where. What moved is kept in the
history entry, so undo and redo move it back and forth. Shapes and text boxes stay put on purpose.
"""

from __future__ import annotations

from collections import deque
from typing import Any

from gridora_contracts.models import Cell, CellPatchDelta, Range, Window

from ..db.models import WorkbookRow
from .price_links import KEY as PRICE_LINKS
from .working_copies import Entry, WorkingCopies

ROW_OPS = ("sort", "remove_duplicates")
_NAMES = (PRICE_LINKS, "sparklines")
_CHUNK = 5_000

Rows = dict[int, dict[int, tuple[str | None, str | None]]]  # row -> column -> (formula, value)


def _anchored(row: WorkbookRow, sheet_id: str) -> bool:
    return any(x.get("sheet_id") == sheet_id for n in _NAMES for x in row.meta_json.get(n, []))


def _put(rows: Rows, cell: Cell) -> None:
    value = None if cell.v is None else cell.v.model_dump_json()
    cells = rows.setdefault(cell.r, {})
    if cell.f is None and value is None:
        cells.pop(cell.c, None)
    else:
        cells[cell.c] = (cell.f, value)


async def snapshot(
    engine: Any, copies: WorkingCopies, entry: Entry, row: WorkbookRow, rng: Range
) -> Rows | None:
    """The rows of `rng` as they are now; None when nothing anchored could move."""
    if not _anchored(row, rng.sheet_id):
        return None
    rows: Rows = {r: {} for r in range(rng.r0, rng.r1 + 1)}
    sheet = entry.to_engine(rng.sheet_id)
    for top in range(rng.r0, rng.r1 + 1, _CHUNK):
        window = Window(
            row0=top,
            col0=rng.c0,
            rows=min(_CHUNK, rng.r1 - top + 1),
            cols=rng.c1 - rng.c0 + 1,
        )
        got = await copies.call(entry, engine.get_cells, entry.handle, sheet, window)
        for cell in got.cells:
            _put(rows, cell)
    return rows


def apply_delta(rows: Rows, delta: CellPatchDelta, rng: Range) -> Rows:
    """The remembered rows with the cells the operation changed written over them."""
    out: Rows = {r: dict(cells) for r, cells in rows.items()}
    for cell in delta.after:
        if rng.r0 <= cell.r <= rng.r1 and rng.c0 <= cell.c <= rng.c1:
            _put(out, cell)
    return out


def where_rows_went(before: Rows, after: Rows) -> dict[int, int | None]:
    """Old row -> new row (None: removed). Equal rows keep their order, as the sort does."""
    places: dict[tuple[Any, ...], deque[int]] = {}
    for r in sorted(after):
        places.setdefault(tuple(sorted(after[r].items())), deque()).append(r)
    out: dict[int, int | None] = {}
    for r in sorted(before):
        free = places.get(tuple(sorted(before[r].items())))
        out[r] = free.popleft() if free else None
    return out


def _moved(
    name: str, item: dict[str, Any], went: dict[int, int | None], rng: Range
) -> dict[str, Any] | None:
    """The item at its new place: unchanged when it does not move, None when its row is gone."""
    if name == PRICE_LINKS:
        if item["r"] not in went or not rng.c0 <= item["c"] <= rng.c1:
            return item
        to = went[item["r"]]
        return None if to is None else {**item, "r": to}
    r = item["r0"]
    # a sparkline that draws one row of the range goes with that row
    if r != item["r1"] or r not in went or item["c1"] < rng.c0 or item["c0"] > rng.c1:
        return item
    to = went[r]
    if to is None:
        return None
    anchor = to if item["r"] == r else item["r"]
    return {**item, "r": anchor, "r0": to, "r1": to}


def move(row: WorkbookRow, went: dict[int, int | None], rng: Range) -> list[dict[str, Any]]:
    """Move what is anchored in the range; returns the record for the history entry."""
    meta = dict(row.meta_json)
    record: list[dict[str, Any]] = []
    for name in _NAMES:
        out: list[dict[str, Any]] = []
        for item in meta.get(name, []):
            new = item
            if item.get("sheet_id") == rng.sheet_id:
                moved = _moved(name, item, went, rng)
                if moved != item:
                    record.append({"name": name, "before": item, "after": moved})
                new = moved
            if new is not None:
                out.append(new)
        if name in meta:
            meta[name] = out
    if record:
        row.meta_json = meta
    return record


def replay(row: WorkbookRow, record: list[dict[str, Any]], *, undo: bool) -> None:
    """Undo (or redo) the moves of one history entry."""
    old_key, new_key = ("after", "before") if undo else ("before", "after")
    meta = dict(row.meta_json)
    for name in _NAMES:
        changes = [x for x in record if x["name"] == name]
        if not changes:
            continue
        items = list(meta.get(name, []))
        adding = []
        for change in changes:  # take all out first: rows swap places
            if change[old_key] is not None:
                if change[old_key] not in items:
                    continue  # changed or removed by hand since: leave it alone
                items.remove(change[old_key])
            if change[new_key] is not None:
                adding.append(change[new_key])
        meta[name] = items + adding
    row.meta_json = meta


def record_moves(
    row: WorkbookRow, rows: Rows, delta: CellPatchDelta, rng: Range, op_type: str
) -> tuple[CellPatchDelta, Rows]:
    """One step of an operation or tool: move what follows and note it on the delta."""
    after = apply_delta(rows, delta, rng)
    if op_type in ROW_OPS:
        record = move(row, where_rows_went(rows, after), rng)
        if record:
            delta = delta.model_copy(update={"sidecars": record})
    return delta, after
