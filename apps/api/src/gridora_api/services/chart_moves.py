"""Charts follow the rows and columns they are drawn from.

The source range, the column numbers inside it and the place of the chart move with an insert or
delete. A chart whose data was deleted is marked, so it says so instead of drawing other cells.
The history entry keeps the old and new definition for undo and redo.
"""

from __future__ import annotations

import copy
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import ChartRow, WorkbookRow

REMOVED = "source_removed"


def _line(i: int, op: str, at: int, count: int) -> int | None:
    """Where row / column `i` goes (None: deleted)."""
    if i < at:
        return i
    if op == "insert":
        return i + count
    return i - count if i >= at + count else None


def _span(lo: int, hi: int, op: str, at: int, count: int) -> tuple[int, int] | None:
    if op == "insert":
        return (lo + count if lo >= at else lo), (hi + count if hi >= at else hi)
    end = at + count
    new_lo = lo if lo < at else max(lo - count, at)
    new_hi = hi if hi < at else max(hi - count, at - 1) if hi < end else hi - count
    return None if new_hi < new_lo else (new_lo, new_hi)


def _columns(spec: dict[str, Any], old_c0: int, new_c0: int, op: str, at: int, count: int) -> bool:
    """Renumber column references given as positions inside the range. False: one was deleted."""

    def move(ref: Any) -> Any:
        if not isinstance(ref, int) or isinstance(ref, bool):
            return ref  # a header name stays valid
        new = _line(old_c0 + ref, op, at, count)
        if new is None:
            raise LookupError
        return new - new_c0

    try:
        for series in spec.get("series", []):
            for key in ("value_col", "category_col"):
                if series.get(key) is not None:
                    series[key] = move(series[key])
        for item in spec.get("filters", []):
            item["column"] = move(item["column"])
        if spec.get("series_by") is not None:
            spec["series_by"] = move(spec["series_by"])
    except LookupError:
        return False
    types = (spec.get("options") or {}).get("column_types")
    if types:
        kept = {}
        for key, value in types.items():
            new = _line(old_c0 + int(key), op, at, count) if key.isdigit() else None
            if new is not None:
                kept[str(new - new_c0)] = value
        spec["options"]["column_types"] = kept
    return True


def moved_spec(
    spec: dict[str, Any], sheet_id: str, axis: str, op: str, at: int, count: int
) -> dict[str, Any]:
    """The definition after the change (equal to `spec` when nothing of it is touched)."""
    out = copy.deepcopy(spec)
    place = out.get("placement")
    if place and place.get("sheet_id") == sheet_id:
        key = "r" if axis == "row" else "c"
        new = _line(place[key], op, at, count)
        place[key] = at if new is None else new
    source = out.get("source") or {}
    rng = source.get("range")
    if out.get(REMOVED) or not rng or rng.get("sheet_id") != sheet_id:
        return out
    lo, hi = ("r0", "r1") if axis == "row" else ("c0", "c1")
    span = _span(rng[lo], rng[hi], op, at, count)
    if span is None:
        out[REMOVED] = True
        return out
    old_c0 = rng["c0"]
    rng[lo], rng[hi] = span
    if axis == "col" and not _columns(out, old_c0, rng["c0"], op, at, count):
        out = copy.deepcopy(spec)
        out[REMOVED] = True
    return out


async def _rows(db: AsyncSession, row: WorkbookRow) -> list[ChartRow]:
    query = select(ChartRow).where(
        ChartRow.owner_id == row.owner_id, ChartRow.document_id == row.id
    )
    return list((await db.execute(query)).scalars().all())


async def shift(
    db: AsyncSession,
    row: WorkbookRow,
    sheet_id: str,
    axis: str,
    op: str,
    at: int,
    count: int,
) -> list[dict[str, Any]]:
    """Move the workbook's charts; returns the record for the history entry."""
    record = []
    for chart in await _rows(db, row):
        new = moved_spec(chart.spec_json, sheet_id, axis, op, at, count)
        if new != chart.spec_json:
            record.append({"id": str(chart.id), "before": chart.spec_json, "after": new})
            chart.spec_json = new
    return record


async def replay(db: AsyncSession, record: list[dict[str, Any]], *, undo: bool) -> None:
    for item in record:
        chart = await db.get(ChartRow, uuid.UUID(item["id"]))
        old, new = ("after", "before") if undo else ("before", "after")
        if chart is not None and chart.spec_json == item[old]:  # not edited since
            chart.spec_json = item[new]


async def copy_sheet(
    db: AsyncSession, row: WorkbookRow, source: str, new: str
) -> list[dict[str, Any]]:
    """The charts of a copied sheet are copied with it; returns what was made."""
    made = []
    for chart in await _rows(db, row):
        spec = copy.deepcopy(chart.spec_json)
        rng = (spec.get("source") or {}).get("range") or {}
        if rng.get("sheet_id") != source:
            continue
        rng["sheet_id"] = new
        place = spec.get("placement")
        if place and place.get("sheet_id") == source:
            place["sheet_id"] = new
        spec["origin"] = None  # a new chart of the copy, not the opened file's one
        made.append({"id": str(uuid.uuid4()), "spec": spec})
    await add(db, row, made)
    return made


async def add(db: AsyncSession, row: WorkbookRow, made: list[dict[str, Any]]) -> None:
    for item in made:
        db.add(
            ChartRow(
                id=uuid.UUID(item["id"]),
                owner_id=row.owner_id,
                document_id=row.id,
                spec_json=item["spec"],
            )
        )


async def remove(db: AsyncSession, made: list[dict[str, Any]]) -> None:
    for item in made:
        chart = await db.get(ChartRow, uuid.UUID(item["id"]))
        if chart is not None:
            await db.delete(chart)
