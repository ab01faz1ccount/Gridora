"""Pivot report: group the rows of a source range by chosen fields and aggregate chosen values.

Pure functions over plain Python values, so they are easy to test; the route reads the cells
and writes the result."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal

Fn = Literal["sum", "avg", "count", "min", "max"]
Scalar = float | str | None


Group = Literal["year", "month", "yearmonth"] | None


@dataclass(frozen=True)
class Field:
    field: int  # column offset inside the source range
    group: Group = None  # for a date: group by its Jalali year / month / both


def jalali(iso: str) -> tuple[int, int, int] | None:
    """Gregorian 'YYYY-MM-DD' to Jalali (year, month, day)."""
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})", iso)
    if not m:
        return None
    gy, gm, gd = (int(x) for x in m.groups())
    if not (1 <= gm <= 12 and 1 <= gd <= 31):
        return None
    cum = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)
    gy2 = gy + 1 if gm > 2 else gy
    days = (
        355666
        + 365 * gy
        + (gy2 + 3) // 4
        - (gy2 + 99) // 100
        + (gy2 + 399) // 400
        + gd
        + cum[gm - 1]
    )
    jy = -1595 + 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    jm, jd = (
        (1 + days // 31, 1 + days % 31)
        if days < 186
        else (7 + (days - 186) // 30, 1 + (days - 186) % 30)
    )
    return jy, jm, jd


def group_label(v: Any, g: Group, blank: str, months: tuple[str, ...] = ()) -> str:
    if g is None:
        return label(v, blank)
    j = jalali(v) if isinstance(v, Day) else None
    if j is None:
        return blank if v is None or v == "" else label(v, blank)
    if g == "year":
        return f"{j[0]}"
    name = f" {months[j[1] - 1]}" if len(months) == 12 else ""
    if g == "month":
        return f"{j[1]:02d}{name}"
    return f"{j[0]}/{j[1]:02d}{name}"


@dataclass(frozen=True)
class ValueSpec:
    field: int  # column offset inside the source range
    fn: Fn = "sum"


@dataclass(frozen=True)
class Filter:
    field: int
    keep: frozenset[str]  # the labels that stay


@dataclass(frozen=True)
class Spec:
    rows: tuple[Field, ...]
    cols: tuple[Field, ...]
    values: tuple[ValueSpec, ...]
    filters: tuple[Filter, ...] = ()
    total_rows: bool = True  # a grand total column at the right
    total_cols: bool = True  # a grand total row at the bottom


class TooLarge(ValueError):
    """The finished table would have more cells than the caller accepts."""


class Day(str):
    """A real date cell (ISO text); plain text that only looks like a date is not one."""


def label(v: Any, blank: str) -> str:
    """How a cell value is shown as a group name. Dates show as Jalali."""
    if v is None or v == "":
        return blank
    if isinstance(v, Day):
        j = jalali(v)
        return f"{j[0]}/{j[1]:02d}/{j[2]:02d}" if j else str(v)
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float) and v == int(v) and abs(v) < 1e15:
        return str(int(v))
    return str(v)


def natural(s: str) -> list[Any]:
    return [
        (0, int(p), "") if p.isdigit() else (1, 0, p.lower()) for p in re.split(r"(\d+)", s) if p
    ]


def _order(keys: set[tuple[str, ...]], blank: str) -> list[tuple[str, ...]]:
    """Numbers by value, text A-Z, the blank group last."""

    def sort_key(k: tuple[str, ...]) -> tuple[int, list[list[Any]]]:
        return (1 if blank in k else 0, [natural(x) for x in k])

    return sorted(keys, key=sort_key)


def _agg(fn: Fn, nums: list[float], nonblank: int) -> float | None:
    if fn == "count":
        return float(nonblank)
    if not nums:
        return None
    if fn == "sum":
        return float(sum(nums))
    if fn == "avg":
        return round(sum(nums) / len(nums), 4)
    return min(nums) if fn == "min" else max(nums)


def build(
    header: list[str],
    body: list[list[Any]],
    spec: Spec,
    *,
    grand: str,
    blank: str,
    months: tuple[str, ...] = (),
    max_cells: int | None = None,
) -> list[list[Scalar]]:
    """The finished table, header rows first. `body` rows hold float, str, bool or None.
    Every record is visited a fixed number of times; `max_cells` is checked before any summing."""
    kept = []
    for rec in body:
        if all(label(rec[f.field], blank) in f.keep for f in spec.filters):
            kept.append(rec)

    def rkey(rec: list[Any]) -> tuple[str, ...]:
        return tuple(group_label(rec[f.field], f.group, blank, months) for f in spec.rows)

    def ckey(rec: list[Any]) -> tuple[str, ...]:
        return tuple(group_label(rec[f.field], f.group, blank, months) for f in spec.cols)

    cells: dict[tuple[tuple[str, ...], tuple[str, ...]], list[list[Any]]] = {}
    by_row: dict[tuple[str, ...], list[list[Any]]] = {}
    by_col: dict[tuple[str, ...], list[list[Any]]] = {}
    for rec in kept:
        rk_, ck_ = rkey(rec), ckey(rec)
        cells.setdefault((rk_, ck_), []).append(rec)
        by_row.setdefault(rk_, []).append(rec)
        by_col.setdefault(ck_, []).append(rec)
    if max_cells is not None:
        width = max(len(spec.rows), 1) + (len(by_col) + int(spec.total_rows)) * len(spec.values)
        if width * (len(by_row) + 1 + int(spec.total_cols)) > max_cells:
            raise TooLarge
    row_keys = _order(set(by_row), blank)
    col_keys = _order(set(by_col), blank)
    many = len(spec.values) > 1

    def value_of(recs: list[list[Any]], v: ValueSpec) -> float | None:
        raw = [r[v.field] for r in recs]
        nums = [float(x) for x in raw if isinstance(x, (int, float)) and not isinstance(x, bool)]
        return _agg(v.fn, nums, sum(1 for x in raw if x is not None and x != ""))

    def line(rk: tuple[str, ...] | None) -> list[Scalar]:
        out: list[Scalar] = []
        for ck in col_keys:
            for v in spec.values:
                recs = cells.get((rk, ck), []) if rk is not None else by_col[ck]
                out.append(value_of(recs, v) if recs else None)
        if spec.total_rows:
            for v in spec.values:
                recs = kept if rk is None else by_row[rk]
                out.append(value_of(recs, v) if recs else None)
        return out

    def vname(v: ValueSpec) -> str:
        return header[v.field]

    head: list[Scalar] = [header[f.field] for f in spec.rows] or [""]
    for ck in col_keys:
        for v in spec.values:
            name = " / ".join(ck) if ck else ""
            head.append(
                f"{name} / {vname(v)}"
                if many and name
                else (vname(v) if many or not name else name)
            )
    if spec.total_rows:
        for v in spec.values:
            head.append(f"{grand} / {vname(v)}" if many else grand)
    out: list[list[Scalar]] = [head]
    for rk in row_keys:
        out.append([*(rk or ("",)), *line(rk)])
    if spec.total_cols:
        out.append([grand, *([""] * (max(len(spec.rows), 1) - 1)), *line(None)])
    return out
