"""Cells whose value is a price read from a product page.

The link is kept with the workbook (meta_json); the cell holds the rial price as a number."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from decimal import Decimal
from types import SimpleNamespace
from typing import Any, cast

import httpx
from gridora_contracts.models import CellEdit, ErrorDetail, NumValue

from ..core.errors import DomainError
from ..db.models import WorkbookRow
from .price_scrape import (
    BUDGET_S,
    Found,
    PriceError,
    Unit,
    fetch_html,
    find_price,
    to_rial,
)

KEY = "price_links"
MAX_LINKS_PER_REFRESH = 60
CONCURRENCY = 6
REFRESH_BUDGET_S = 100.0  # the whole refresh; nginx gives up on a request after 120 s


def links_of(row: WorkbookRow, sheet_id: str | None = None) -> list[dict[str, Any]]:
    raw = cast("list[dict[str, Any]]", row.meta_json.get(KEY, []))
    return [dict(x) for x in raw if sheet_id is None or x["sheet_id"] == sheet_id]


def _save(row: WorkbookRow, links: list[dict[str, Any]]) -> None:
    meta = dict(row.meta_json)
    meta[KEY] = links
    row.meta_json = meta


def put_link(row: WorkbookRow, link: dict[str, Any]) -> None:
    rest = [x for x in links_of(row) if not _same(x, link["sheet_id"], link["r"], link["c"])]
    _save(row, [*rest, link])


def remove_link(row: WorkbookRow, sheet_id: str, r: int, c: int) -> bool:
    before = links_of(row)
    after = [x for x in before if not _same(x, sheet_id, r, c)]
    if len(after) != len(before):
        _save(row, after)
    return len(after) != len(before)


def _same(x: dict[str, Any], sheet_id: str, r: int, c: int) -> bool:
    return bool(x["sheet_id"] == sheet_id and x["r"] == r and x["c"] == c)


def shift(
    row: WorkbookRow, sheet_id: str, axis: str, op: str, at: int, count: int, *, undo: bool
) -> None:
    """Links follow an insert or delete of rows/columns (and undo/redo); deleted ones go."""
    for name in (KEY, "text_boxes", "shapes"):  # anchored to a cell
        _shift_list(row, name, sheet_id, axis, op, at, count, undo=undo)
    _shift_sparklines(row, sheet_id, axis, op, at, count, undo=undo)
    _shift_pivots(row, sheet_id, axis, op, at, count, undo=undo)


_SHIFTED = (KEY, "text_boxes", "shapes", "sparklines", "pivots")


def _one(name: str, item: dict[str, Any], sheet_id: str, axis: str, op: str, at: int, count: int,
         *, undo: bool) -> dict[str, Any] | None:
    probe = cast("WorkbookRow", SimpleNamespace(meta_json={name: [item]}))
    shift(probe, sheet_id, axis, op, at, count, undo=undo)
    left = probe.meta_json[name]
    return dict(left[0]) if left else None


def lossy(
    row: WorkbookRow, sheet_id: str, axis: str, op: str, at: int, count: int
) -> list[dict[str, Any]]:
    """The objects that shifting back would NOT put where they were (removed with a deleted line,
    or clamped to it). Kept in the history entry so that undo is exact."""
    out: list[dict[str, Any]] = []
    for name in _SHIFTED:
        for index, item in enumerate(row.meta_json.get(name, [])):
            after = _one(name, item, sheet_id, axis, op, at, count, undo=False)
            back = None
            if after is not None:
                back = _one(name, after, sheet_id, axis, op, at, count, undo=True)
            if back != item:
                out.append({"name": name, "index": index, "item": item, "back": back})
    return out


def restore(row: WorkbookRow, saved: list[dict[str, Any]]) -> None:
    """After shifting back: put what `lossy` kept where it was."""
    meta = dict(row.meta_json)
    for entry in saved:
        name, item, back = entry["name"], entry["item"], entry["back"]
        items = list(meta.get(name, []))
        if back is not None:
            if back in items:
                items[items.index(back)] = item
        else:
            same = ("id",) if "id" in item else ("sheet_id", "r", "c")
            if not any(all(x.get(k) == item.get(k) for k in same) for x in items):
                items.insert(min(entry["index"], len(items)), item)
        meta[name] = items
    row.meta_json = meta


def _edge(pos: int, at: int, count: int, inserting: bool, *, last: bool) -> int:
    """Where one end of a range lands. A deleted end moves to the nearest line that is left."""
    if inserting:
        return pos + count if pos >= at else pos
    if pos < at:
        return pos
    if pos >= at + count:
        return pos - count
    return at - 1 if last else at


def _shift_sparklines(
    row: WorkbookRow, sheet_id: str, axis: str, op: str, at: int, count: int, *, undo: bool
) -> None:
    """A sparkline follows its cell and its values; it goes when either is deleted."""
    inserting = (op == "insert") != undo
    a, b, k = ("r0", "r1", "r") if axis == "row" else ("c0", "c1", "c")
    before = cast("list[dict[str, Any]]", row.meta_json.get("sparklines", []))
    out: list[dict[str, Any]] = []
    for item in before:
        x = dict(item)
        if x["sheet_id"] == sheet_id:
            if not inserting and at <= x[k] < at + count:
                continue
            x[k] = _edge(x[k], at, count, inserting, last=False)
            x[a] = _edge(x[a], at, count, inserting, last=False)
            x[b] = _edge(x[b], at, count, inserting, last=True)
            if x[b] < x[a]:
                continue
        out.append(x)
    if out != before:
        meta = dict(row.meta_json)
        meta["sparklines"] = out
        row.meta_json = meta


def _shift_pivots(
    row: WorkbookRow, sheet_id: str, axis: str, op: str, at: int, count: int, *, undo: bool
) -> None:
    """A pivot follows its source range and its result area; it goes when its source is deleted."""
    inserting = (op == "insert") != undo
    r = axis == "row"
    before = cast("list[dict[str, Any]]", row.meta_json.get("pivots", []))
    out: list[dict[str, Any]] = []
    for item in before:
        x = dict(item)
        if x["sheet_id"] == sheet_id:
            lo, hi = ("r0", "r1") if r else ("c0", "c1")
            x[lo] = _edge(x[lo], at, count, inserting, last=False)
            x[hi] = _edge(x[hi], at, count, inserting, last=True)
            if x[hi] < x[lo] or (x[hi] == x[lo] and r):
                continue
            o0, o1 = ("out_r", "out_r1") if r else ("out_c", "out_c1")
            x[o0] = _edge(x[o0], at, count, inserting, last=False)
            if x.get(o1) is not None:
                x[o1] = max(x[o0], _edge(x[o1], at, count, inserting, last=True))
        out.append(x)
    if out != before:
        meta = dict(row.meta_json)
        meta["pivots"] = out
        row.meta_json = meta


def _shift_list(
    row: WorkbookRow,
    name: str,
    sheet_id: str,
    axis: str,
    op: str,
    at: int,
    count: int,
    *,
    undo: bool,
) -> None:
    inserting = (op == "insert") != undo
    key = "r" if axis == "row" else "c"
    before = cast("list[dict[str, Any]]", row.meta_json.get(name, []))
    out: list[dict[str, Any]] = []
    for item in before:
        x = dict(item)
        if x["sheet_id"] == sheet_id:
            pos = x[key]
            if inserting and pos >= at:
                x[key] = pos + count
            elif not inserting and pos >= at:
                if pos < at + count:
                    if name in (
                        "text_boxes",
                        "shapes",
                    ):  # a box or shape does not vanish with its row: it moves to the line's start
                        x[key] = at
                        out.append(x)
                    continue
                x[key] = pos - count
        out.append(x)
    if out != before:
        meta = dict(row.meta_json)
        meta[name] = out
        row.meta_json = meta


@dataclass(frozen=True)
class Fetched:
    rial: Decimal
    found: Found


def error(code: str, message: str = "") -> DomainError:
    return DomainError(
        "validation_failed", details=[ErrorDetail(code=code, message=message or code)]
    )


def as_error(e: PriceError) -> DomainError:
    return error(e.code, str(e.info.get("amount", "")) or e.code)


async def read_price(
    url: str,
    unit: Unit | None,
    client: httpx.AsyncClient,
    *,
    resolve: bool = True,
    budget: float = BUDGET_S,
) -> Fetched:
    try:
        html = await fetch_html(url, client, resolve=resolve, budget=budget)
        found = find_price(html)
        return Fetched(to_rial(found, unit), found)
    except PriceError as e:
        raise as_error(e) from e


def price_edit(r: int, c: int, rial: Decimal) -> CellEdit:
    n = float(rial)
    return CellEdit(r=r, c=c, value=NumValue(n=n))


async def read_many(
    links: list[dict[str, Any]], client: httpx.AsyncClient, *, resolve: bool = True
) -> list[tuple[dict[str, Any], Fetched | DomainError]]:
    gate = asyncio.Semaphore(CONCURRENCY)
    loop = asyncio.get_running_loop()
    deadline = loop.time() + REFRESH_BUDGET_S

    async def one(x: dict[str, Any]) -> tuple[dict[str, Any], Fetched | DomainError]:
        async with gate:
            left = deadline - loop.time()
            if left <= 1:
                return x, error("price.timeout")
            try:
                got = await read_price(
                    x["url"], x.get("unit"), client, resolve=resolve, budget=min(BUDGET_S, left)
                )
                return x, got
            except DomainError as e:
                return x, e

    return list(await asyncio.gather(*(one(x) for x in links[:MAX_LINKS_PER_REFRESH])))
