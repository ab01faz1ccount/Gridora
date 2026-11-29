"""The header filter (Excel's AutoFilter): which rows of a range a sheet shows.

A filter is a range whose first row holds the headers, plus per column the values that may stay
visible. A row is hidden when any filtered column does not accept its value. Values are compared as
a person sees them (a number as its format shows it, text without regard to case), never by their
stored bytes. Dates are compared by day.

This is a VIEW: it changes which rows are shown, never a cell. Editing a cell does not re-run the
filter (as in Excel); setting the filter again does. Hidden rows are also what SUBTOTAL ignores.

Keys name a value: "b" blank, "t:<text, case-folded>" text/number/boolean/error as shown,
"d:<serial day>" a date. The label is what the person saw (kept so a file written later shows it).
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Any

from ..errors import validation_failed
from .dates import serial_to_iso
from .values import BOOL, ERR, ERR_CODES, NUM, STR
from .workbook import SheetState, WorkbookState

BLANK = "b"
MAX_KEYS = 100_000
MAX_KEY_CHARS = 400
_KIND_ORDER = {"num": 0, "date": 1, "text": 2, "bool": 3, "err": 4, "blank": 5}


@dataclass
class Criterion:
    keys: dict[str, str]  # key -> label
    exclude: bool = False  # True: every value EXCEPT these keys

    def accepts(self, key: str) -> bool:
        return (key in self.keys) != self.exclude


@dataclass
class AutoFilter:
    r0: int  # header row
    c0: int
    r1: int  # last data row
    c1: int
    criteria: dict[int, Criterion] = field(default_factory=dict)  # absolute column -> criterion
    locked: bool = False  # the file has filters this engine cannot edit (custom, top 10, colour ...)


# -- what a cell is, as a filter sees it --------------------------------------------------------
def _fold(s: str) -> str:
    return s.casefold()


def cell_entry(state: WorkbookState, tag: int, val: float, style: int) -> tuple[str, str, str, float]:
    """(key, label, kind, sort value) of one stored cell."""
    if tag == STR:
        s = state.strings.get(int(val))
        if s == "":
            return BLANK, "", "blank", 0.0
        return "t:" + _fold(s), s, "text", 0.0
    if tag == NUM:
        styles = state.styles
        if styles is not None and 0 < style < len(styles.xf_is_date) and styles.xf_is_date[style] and val >= 1:
            day = int(val // 1)
            iso = serial_to_iso(float(day), state.date_system)
            if iso is not None:
                return f"d:{day}", iso, "date", float(day)
        label = _shown(state, val, style)
        return "t:" + _fold(label), label, "num", val
    if tag == BOOL:
        label = "TRUE" if val else "FALSE"
        return "t:" + label.lower(), label, "bool", val
    if tag == ERR:
        label = ERR_CODES[int(val)]
        return "t:" + label.lower(), label, "err", 0.0
    return BLANK, "", "blank", 0.0  # empty cell, or a formula without a value


def _shown(state: WorkbookState, val: float, style: int) -> str:
    from ..formula.numfmt import format_value, general_text

    styles = state.styles
    code = styles.xf_code[style] if styles is not None and 0 < style < len(styles.xf_code) else None
    if code:
        try:
            return format_value(val, code, state.date_system == "1904")
        except Exception:  # noqa: BLE001 - an unusual format code: the plain number is what is shown
            return general_text(val)
    return general_text(val)


# -- which rows a filter hides ------------------------------------------------------------------
def compute_hidden(state: WorkbookState, sheet: SheetState, af: AutoFilter, skip_col: int | None = None) -> set[int]:
    """Rows of the data area that some column's criterion rejects (`skip_col`'s own criterion left out)."""
    lo, hi = af.r0 + 1, af.r1
    hidden: set[int] = set()
    if hi < lo:
        return hidden
    sheet.ensure(lo, hi + 1)
    for col, crit in af.criteria.items():
        if col == skip_col:
            continue
        tags, vals, styles = sheet.store.column_arrays(col, lo, hi)
        verdict: dict[tuple[int, float, int], bool] = {}
        for i in range(len(tags)):
            slot = (tags[i], vals[i], styles[i])
            ok = verdict.get(slot)
            if ok is None:
                ok = verdict[slot] = crit.accepts(cell_entry(state, *slot)[0])
            if not ok:
                hidden.add(lo + i)
    return hidden


def distinct_values(
    state: WorkbookState, sheet: SheetState, af: AutoFilter, col: int, search: str = "", limit: int = 500
) -> dict[str, Any]:
    """The values of one column for its menu: only rows the OTHER columns leave visible (as in Excel),
    each with how many rows hold it and whether it is currently accepted."""
    lo, hi = af.r0 + 1, af.r1
    others = compute_hidden(state, sheet, af, skip_col=col)
    counts: Counter[str] = Counter()
    info: dict[str, tuple[str, str, float]] = {}
    if hi >= lo:
        sheet.ensure(lo, hi + 1)
        tags, vals, styles = sheet.store.column_arrays(col, lo, hi)
        seen: dict[tuple[int, float, int], str] = {}
        for i in range(len(tags)):
            if lo + i in others:
                continue
            slot = (tags[i], vals[i], styles[i])
            key = seen.get(slot)
            if key is None:
                key, label, kind, sv = cell_entry(state, *slot)
                seen[slot] = key
                info.setdefault(key, (label, kind, sv))
            counts[key] += 1
    crit = af.criteria.get(col)
    needle = search.strip().casefold()
    rows = []
    for key, n in counts.items():
        label, kind, sv = info[key]
        if needle and needle not in label.casefold():
            continue
        entry: dict[str, Any] = {"key": key, "label": label, "kind": kind, "count": n,
                                 "selected": True if crit is None else crit.accepts(key)}
        if kind == "date":
            entry["iso"] = label
        rows.append((_KIND_ORDER[kind], sv if kind in ("num", "date") else 0.0, label.casefold(), entry))
    rows.sort(key=lambda t: (t[0], t[1], t[2]))
    total = len(rows)
    return {"entries": [e for *_k, e in rows[: max(1, limit)]], "total": total, "truncated": total > limit,
            "rows": max(0, hi - lo + 1) - len(others)}


# -- the sheet's hidden rows --------------------------------------------------------------------
def effective_hidden(state: WorkbookState, sheet: SheetState) -> set[int]:
    """Rows not shown: the file's hidden rows (minus those a filter released) plus the filter's."""
    src = getattr(sheet.lazy, "source", None)
    base: set[int] = set(src.hidden_rows) if src is not None else set()
    if sheet.autofilter is None and not sheet.filter_released:
        return base
    cached = sheet.hidden_cache
    if cached is not None:
        return cached
    if sheet.autofilter is not None and sheet.filter_hidden is None:
        sheet.filter_hidden = compute_hidden(state, sheet, sheet.autofilter)
    out = (base - sheet.filter_released) | (sheet.filter_hidden or set())
    sheet.hidden_cache = out
    return out


def filtered_rows(state: WorkbookState, sheet: SheetState) -> set[int]:
    """Rows hidden by the filter itself (SUBTOTAL skips these whichever function number it is given)."""
    if sheet.autofilter is None:
        return set()
    if sheet.filter_hidden is None:
        sheet.filter_hidden = compute_hidden(state, sheet, sheet.autofilter)
    return sheet.filter_hidden


def hidden_runs(rows: set[int]) -> list[list[int]]:
    """Sorted rows as inclusive [first, last] runs."""
    out: list[list[int]] = []
    for r in sorted(rows):
        if out and r == out[-1][1] + 1:
            out[-1][1] = r
        else:
            out.append([r, r])
    return out


def invalidate(sheet: SheetState) -> None:
    sheet.hidden_cache = None


# -- the filter as plain data (what the API stores and the UI sends) -----------------------------
def to_spec(af: AutoFilter) -> dict[str, Any]:
    return {
        "range": {"r0": af.r0, "c0": af.c0, "r1": af.r1, "c1": af.c1},
        "columns": {str(c): {"keys": [[k, lab] for k, lab in cr.keys.items()], "exclude": cr.exclude}
                    for c, cr in sorted(af.criteria.items())},
        "locked": af.locked,
    }


def _bad(msg: str) -> Exception:
    return validation_failed("filter.bad_spec", msg)


def from_spec(spec: Any, max_rows: int, max_cols: int) -> AutoFilter:
    """Validate what a client sent. Never trusts the shape."""
    if not isinstance(spec, dict) or not isinstance(spec.get("range"), dict):
        raise _bad("The filter needs a range.")
    rg = spec["range"]
    try:
        r0, c0, r1, c1 = (rg[k] for k in ("r0", "c0", "r1", "c1"))
    except KeyError:
        raise _bad("The filter range needs r0, c0, r1 and c1.") from None
    for v in (r0, c0, r1, c1):
        if type(v) is not int or v < 0:
            raise _bad("The filter range must be whole, non-negative numbers.")
    if r1 < r0 or c1 < c0 or r1 >= max_rows or c1 >= max_cols:
        raise _bad("The filter range is outside the sheet.")
    cols = spec.get("columns", {})
    if not isinstance(cols, dict) or len(cols) > c1 - c0 + 1:
        raise _bad("The filter columns are not valid.")
    criteria: dict[int, Criterion] = {}
    total = 0
    for name, body in cols.items():
        try:
            c = int(name)
        except (TypeError, ValueError):
            raise _bad("A filter column is not a number.") from None
        if not (c0 <= c <= c1) or not isinstance(body, dict):
            raise _bad("A filter column is outside the filter range.")
        raw = body.get("keys", [])
        if not isinstance(raw, list):
            raise _bad("A filter column needs a list of values.")
        keys: dict[str, str] = {}
        for item in raw:
            if not (isinstance(item, (list, tuple)) and len(item) == 2 and isinstance(item[0], str) and isinstance(item[1], str)):
                raise _bad("A filter value is not valid.")
            k, label = item
            if len(k) > MAX_KEY_CHARS or len(label) > MAX_KEY_CHARS or not _valid_key(k):
                raise _bad("A filter value is not valid.")
            keys[k] = label
        total += len(keys)
        if total > MAX_KEYS:
            raise _bad("The filter lists too many values.")
        exclude = body.get("exclude", False)
        if not isinstance(exclude, bool):
            raise _bad("A filter column's exclude flag must be true or false.")
        if keys or exclude:
            criteria[c] = Criterion(keys, exclude)
    return AutoFilter(r0, c0, r1, c1, criteria, bool(spec.get("locked", False)))


def _valid_key(k: str) -> bool:
    return k == BLANK or k.startswith("t:") or (k.startswith("d:") and k[2:].isdigit())


def current_region(sheet: SheetState, r: int, c: int, max_rows: int) -> tuple[int, int, int, int]:
    """The block of non-empty cells around (r, c), grown in every direction until a fully empty
    row/column borders it (Excel's Ctrl+A / Ctrl+Shift+L region). An empty cell gives itself."""
    rows, cols = sheet.store.used_size()
    if sheet.lazy is not None:
        hr, hc = sheet.lazy.used_hint()
        rows, cols = max(rows, hr), max(cols, hc)
    rows, cols = min(rows, max_rows), max(cols, 1)
    sheet.ensure(0, max(rows - 1, 0))

    def filled(r_: int, c_: int) -> bool:
        return sheet.store.get(r_, c_)[0] not in (0, 5)

    if r >= rows or c >= cols or r < 0 or c < 0:
        r, c = max(r, 0), max(c, 0)
        return r, c, r, c
    r0 = r1 = r
    c0 = c1 = c
    if not filled(r0, c0) and not any(filled(r0 + dr, c0 + dc) for dr in (-1, 0, 1) for dc in (-1, 0, 1)
                                      if 0 <= r0 + dr < rows and 0 <= c0 + dc < cols):
        return r0, c0, r1, c1
    grown = True
    while grown:
        grown = False
        if r0 > 0 and any(filled(r0 - 1, x) for x in range(max(c0 - 1, 0), min(c1 + 2, cols))):
            r0 -= 1
            grown = True
        if r1 < rows - 1 and any(filled(r1 + 1, x) for x in range(max(c0 - 1, 0), min(c1 + 2, cols))):
            r1 += 1
            grown = True
        if c0 > 0 and any(filled(y, c0 - 1) for y in range(max(r0 - 1, 0), min(r1 + 2, rows))):
            c0 -= 1
            grown = True
        if c1 < cols - 1 and any(filled(y, c1 + 1) for y in range(max(r0 - 1, 0), min(r1 + 2, rows))):
            c1 += 1
            grown = True
    return r0, c0, r1, c1
