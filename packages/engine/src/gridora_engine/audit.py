"""Silent mistakes in a sheet's formulas (contract 0.14.0). Read only, rule based, no guessing.

A formula is reduced to its *shape*: the same formula copied down a column has the same shape because references are
compared by their offset from the cell (a reference with `$` is compared as it is). Three things are looked for:

* a typed number in the middle of a run of formulas of one shape ("hard-coded number");
* a formula whose shape differs from its two neighbours, which agree with each other ("inconsistent formula");
* SUM, AVERAGE and friends over a range that holds numbers stored as text, which they skip silently.

Only cells that have a neighbour on both sides are judged, so headers, totals and the ends of a block are never
flagged just for being different. Each cell is reported once, for the clearest reason.
"""
from __future__ import annotations

from dataclasses import fields, is_dataclass
from typing import TYPE_CHECKING, Any

from gridora_contracts.models import (
    AuditIssue,
    AuditResult,
    Cell,
    ErrValue,
    NumValue,
    StrValue,
    Window,
)

from .explain import _number_like_text
from .formula.parser import FormulaSyntaxError, Func, Ref, parse, walk

if TYPE_CHECKING:
    from gridora_contracts.protocols import WorkbookHandle

    from .engine import GridoraEngine

MAX_CELLS = 400_000       # cells looked at; a bigger sheet is cut and says so
CHUNK_ROWS = 400
MAX_COLS = 200
MAX_ISSUES = 200
SUM_LIKE = {"SUM", "AVERAGE", "MAX", "MIN", "COUNT", "SUMPRODUCT", "MEDIAN"}
MAX_RANGE_CELLS = 5_000   # a range wider than this is not checked for text numbers


def _shape(node: Any, r: int, c: int) -> Any:
    """The formula with references made relative to the cell: equal for the same formula copied anywhere."""
    if isinstance(node, Ref):
        def part(v: int, absolute: bool, here: int) -> int | str:
            return f"${v}" if absolute else v - here
        return ("ref", node.sheet, part(node.r0, node.abs_r0, r), part(node.c0, node.abs_c0, c),
                part(node.r1, node.abs_r1, r), part(node.c1, node.abs_c1, c), node.full_col, node.full_row)
    if is_dataclass(node) and not isinstance(node, type):
        return (type(node).__name__, *(_shape(getattr(node, f.name), r, c) for f in fields(node)))
    if isinstance(node, (list, tuple)):
        return tuple(_shape(x, r, c) for x in node)
    return node


class _Grid:
    def __init__(self) -> None:
        self.cells: dict[tuple[int, int], Cell] = {}
        self.shapes: dict[tuple[int, int], Any] = {}

    def shape(self, r: int, c: int) -> Any:
        key = (r, c)
        if key in self.shapes:
            return self.shapes[key]
        cell = self.cells.get(key)
        out = None
        if cell is not None and cell.f:
            try:
                out = _shape(parse(cell.f.lstrip("=")), r, c)
            except (FormulaSyntaxError, RecursionError):
                out = None
        self.shapes[key] = out
        return out

    def is_constant_number(self, r: int, c: int) -> bool:
        cell = self.cells.get((r, c))
        return cell is not None and not cell.f and isinstance(cell.v, NumValue)


def audit_sheet(engine: GridoraEngine, wb: WorkbookHandle, sheet_id: str) -> AuditResult:
    meta = engine._sheet(wb, sheet_id)[1].meta()
    rows = meta.row_count
    cols = min(meta.col_count, MAX_COLS)
    grid = _Grid()
    scanned = 0
    truncated = False
    row0 = 0
    while row0 < rows:
        take = min(CHUNK_ROWS, rows - row0)
        if scanned + take * cols > MAX_CELLS:
            take = max((MAX_CELLS - scanned) // max(cols, 1), 0)
            truncated = True
            if take == 0:
                break
        win = engine.get_cells(wb, sheet_id, Window(row0=row0, col0=0, rows=take, cols=max(cols, 1)))
        for cell in win.cells:
            if cell.v is not None or cell.f:
                grid.cells[(cell.r, cell.c)] = cell
        scanned += take * cols
        row0 += take
        if truncated:
            break
    issues: dict[tuple[int, int], AuditIssue] = {}

    def add(kind: str, r: int, c: int, **detail: str | int) -> None:
        issues.setdefault((r, c), AuditIssue(kind=kind, sheet_id=sheet_id, r=r, c=c, detail=dict(detail)))

    for (r, c), cell in sorted(grid.cells.items()):
        # judged from both directions: up/down and left/right
        for dr, dc, axis in ((1, 0, "column"), (0, 1, "row")):
            before, after = grid.shape(r - dr, c - dc), grid.shape(r + dr, c + dc)
            if before is None or after is None or before != after:
                continue
            if grid.is_constant_number(r, c):
                add("hardcoded_number", r, c, axis=axis)
            elif cell.f:
                here = grid.shape(r, c)
                if here is not None and here != before:
                    add("inconsistent_formula", r, c, axis=axis)
    for (r, c), cell in sorted(grid.cells.items()):
        if (r, c) in issues or not cell.f:
            continue
        try:
            tree = parse(cell.f.lstrip("="))
        except (FormulaSyntaxError, RecursionError):
            continue
        for n in walk(tree):
            if not (isinstance(n, Func) and n.name.upper() in SUM_LIKE):
                continue
            skipped = _text_numbers(grid, n)
            if skipped:
                add("text_numbers_skipped", r, c, function=n.name.upper(), count=skipped)
                break
    ordered = sorted(issues.values(), key=lambda i: (i.r, i.c))
    return AuditResult(sheet_id=sheet_id, scanned=scanned, issues=ordered[:MAX_ISSUES], total=len(ordered),
                       truncated=truncated or len(ordered) > MAX_ISSUES)


def _text_numbers(grid: _Grid, func: Func) -> int:
    count = 0
    for arg in func.args:
        if not isinstance(arg, Ref) or arg.full_col or arg.full_row or arg.sheet is not None:
            continue
        if (arg.r1 - arg.r0 + 1) * (arg.c1 - arg.c0 + 1) > MAX_RANGE_CELLS:
            continue
        for r in range(arg.r0, arg.r1 + 1):
            for c in range(arg.c0, arg.c1 + 1):
                cell = grid.cells.get((r, c))
                if cell is None or cell.f or isinstance(cell.v, ErrValue):
                    continue
                if isinstance(cell.v, StrValue) and cell.v.s.strip() and _number_like_text(cell.v.s) is not None:
                    count += 1
    return count
