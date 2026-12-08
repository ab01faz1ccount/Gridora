"""What conditional-format rules do to the cells of a window (v0.16.0).

Blank cells never get a look (Excel treats a blank as 0 in "less than"; showing colour on empty cells would only
puzzle people, see docs/LIMITS.md). Where rules clash on one property the first rule in the list wins; a rule with
stop_if_true ends the search for that cell.
"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING

from gridora_contracts.models import (
    BoolValue,
    Cell,
    CellLook,
    ConditionalFormat,
    ConditionalLook,
    DateValue,
    ErrValue,
    NumValue,
    StrValue,
    Window,
)

from .find import fold, shown_text

if TYPE_CHECKING:
    from gridora_contracts.protocols import WorkbookHandle

    from .engine import GridoraEngine

SCAN_CELLS = 400_000   # cells read to find duplicates for one rule; a larger range gets no duplicate colours
CHUNK_ROWS = 500
_NUM = re.compile(r"^-?\d+(\.\d+)?([eE][+-]?\d+)?$")


def _operand(f: str | None) -> float | str | None:
    if f is None:
        return None
    f = f.strip()
    if _NUM.match(f):
        return float(f)
    if len(f) >= 2 and f[0] == f[-1] == '"':
        return f[1:-1].replace('""', '"')
    return None


def _key(cell: Cell) -> tuple[str, object] | None:
    v = cell.v
    if isinstance(v, NumValue):
        return ("n", v.n)
    if isinstance(v, StrValue):
        return ("s", fold(v.s, False)) if v.s != "" else None
    if isinstance(v, BoolValue):
        return ("b", v.b)
    if isinstance(v, DateValue):
        return ("d", v.iso)
    return ("e", v.e) if isinstance(v, ErrValue) else None


def _rank(k: str) -> int:
    return {"n": 0, "d": 0, "s": 1, "b": 2}.get(k, 3)


def _cell_is(cell: Cell, rule: ConditionalFormat) -> bool:
    k = _key(cell)
    a = _operand(rule.formula1)
    if k is None or a is None or rule.operator is None:
        return False
    b = _operand(rule.formula2)

    def cmp(x: float | str) -> int | None:
        kind, val = k
        if kind == "e":
            return None
        mine = fold(str(val), False) if kind == "s" else val
        other = fold(x, False) if isinstance(x, str) else x
        mk, ok = kind if kind in ("s", "b") else "n", "s" if isinstance(x, str) else "n"
        if mk != ok:
            return -1 if _rank(mk) < _rank(ok) else 1
        return (mine > other) - (mine < other)  # type: ignore[operator]

    c = cmp(a)
    if c is None:
        return False
    op = rule.operator
    if op in ("between", "notBetween"):
        c2 = cmp(b) if b is not None else None
        if c2 is None:
            return False
        inside = c >= 0 and c2 <= 0
        return inside if op == "between" else not inside
    return {"equal": c == 0, "notEqual": c != 0, "greaterThan": c > 0, "lessThan": c < 0,
            "greaterThanOrEqual": c >= 0, "lessThanOrEqual": c <= 0}.get(op, False)


def _counts(engine: GridoraEngine, wb: WorkbookHandle, sheet_id: str, rule: ConditionalFormat) -> dict[object, int] | None:
    total = sum((r.r1 - r.r0 + 1) * (r.c1 - r.c0 + 1) for r in rule.ranges)
    if total > SCAN_CELLS:
        return None
    seen: dict[object, int] = {}
    for rg in rule.ranges:
        for r0 in range(rg.r0, rg.r1 + 1, CHUNK_ROWS):
            win = engine.get_cells(wb, sheet_id, Window(
                row0=r0, col0=rg.c0, rows=min(CHUNK_ROWS, rg.r1 - r0 + 1), cols=rg.c1 - rg.c0 + 1))
            for cell in win.cells:
                k = _key(cell)
                if k is not None:
                    seen[k] = seen.get(k, 0) + 1
    return seen


def look_for_window(engine: GridoraEngine, wb: WorkbookHandle, sheet_id: str, rules: list[ConditionalFormat],
                    row0: int, col0: int, rows: int, cols: int) -> ConditionalLook:
    out = ConditionalLook(sheet_id=sheet_id, row0=row0, col0=col0, rows=rows, cols=cols)
    # an `other` rule (colour scale, formula ...) is kept for the file but not drawn by the app
    live = [r for r in rules if r.kind != "other"
            and any(g.r0 < row0 + rows and g.r1 >= row0 and g.c0 < col0 + cols and g.c1 >= col0 for g in r.ranges)]
    if not live:
        return out
    counts: dict[int, dict[object, int] | None] = {
        i: _counts(engine, wb, sheet_id, r) for i, r in enumerate(live) if r.kind in ("duplicateValues", "uniqueValues")
    }
    win = engine.get_cells(wb, sheet_id, Window(row0=row0, col0=col0, rows=rows, cols=cols))
    for cell in sorted(win.cells, key=lambda c: (c.r, c.c)):
        if _key(cell) is None:
            continue
        fill = font = None
        bold = False
        for i, r in enumerate(live):
            if not any(g.r0 <= cell.r <= g.r1 and g.c0 <= cell.c <= g.c1 for g in r.ranges):
                continue
            if r.kind == "cellIs":
                hit = _cell_is(cell, r)
            elif r.kind == "containsText":
                hit = bool(r.text) and fold(r.text or "", False) in fold(shown_text(cell), False)
            else:
                cnt = counts.get(i)
                hit = cnt is not None and ((cnt.get(_key(cell), 0) > 1) == (r.kind == "duplicateValues"))
            if not hit:
                continue
            fill, font, bold = fill or r.fill_color, font or r.font_color, bold or bool(r.bold)
            if r.stop_if_true:
                break
        if fill or font or bold:
            out.cells.append(CellLook(r=cell.r, c=cell.c, fill_color=fill, font_color=font, bold=bold))
    return out
