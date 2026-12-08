"""Unmerge planning (contract 0.11.0): which merges, and which cell edits copy the top-left value into the rest.

A merge never moves cells: only the top-left one holds a value, the others are empty. Removing a merge from the file
therefore does not lose data; copying the value is what makes the covered cells usable for sorting, filtering and pivots.
Formulas are copied as their current value (never as a formula), errors are not copied.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from gridora_contracts.models import CellEdit, ErrValue, Range, StrValue, UnmergePlan, Window

from .errors import GridoraEngineError

if TYPE_CHECKING:
    from gridora_contracts.protocols import WorkbookHandle

    from .engine import GridoraEngine
    from .model.workbook import SheetState

MAX_EDITS = 100_000


def _touches(m: tuple[int, int, int, int], rng: Range) -> bool:
    return not (m[2] < rng.r0 or m[0] > rng.r1 or m[3] < rng.c0 or m[1] > rng.c1)


def plan_unmerge(engine: GridoraEngine, wb: WorkbookHandle, sheet: SheetState, sheet_id: str,
                 ranges: list[Range] | None, fill: bool) -> UnmergePlan:
    chosen = [m for m in sheet.merges if ranges is None or any(_touches(m, r) for r in ranges)]
    plan = UnmergePlan(merges=[Range(sheet_id=sheet_id, r0=m[0], c0=m[1], r1=m[2], c1=m[3]) for m in chosen])
    if not fill:
        return plan
    for r0, c0, r1, c1 in chosen:
        win = engine.get_cells(wb, sheet_id, Window(row0=r0, col0=c0, rows=1, cols=1))
        anchor = next((x for x in win.cells if x.r == r0 and x.c == c0), None)
        v = anchor.v if anchor else None
        if v is None or isinstance(v, ErrValue) or (isinstance(v, StrValue) and v.s == ""):
            continue
        n_new = (r1 - r0 + 1) * (c1 - c0 + 1) - 1
        if len(plan.edits) + n_new > MAX_EDITS:
            raise GridoraEngineError("bad_request", "merge.too_large", "These merged ranges cover too many cells to fill at once.")
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                if (r, c) != (r0, c0):
                    plan.edits.append(CellEdit(r=r, c=c, value=v))
    return plan


def plan_merge(engine: GridoraEngine, wb: WorkbookHandle, sheet: SheetState, sheet_id: str, rng: Range,
               clear: bool) -> list[CellEdit]:
    """The edits that empty every cell of `rng` except the top-left one; refuses what cannot be merged."""
    if (rng.r1 - rng.r0 + 1) * (rng.c1 - rng.c0 + 1) < 2:
        raise GridoraEngineError("bad_request", "merge.single_cell", "Select at least two cells to merge.")
    if rng.r1 >= engine.limits.max_rows or rng.c1 >= engine.limits.max_cols:
        raise GridoraEngineError("bad_request", "merge.out_of_range", "The range is outside the sheet.")
    if any(_touches(m, rng) for m in sheet.merges):
        raise GridoraEngineError("operation_conflict", "merge.overlaps", "The range crosses cells that are already merged.")
    if (rng.r1 - rng.r0 + 1) * (rng.c1 - rng.c0 + 1) > MAX_EDITS:
        raise GridoraEngineError("bad_request", "merge.too_large", "This range covers too many cells to merge at once.")
    edits: list[CellEdit] = []
    held = 0
    for r0 in range(rng.r0, rng.r1 + 1, 500):
        win = engine.get_cells(wb, sheet_id, Window(row0=r0, col0=rng.c0, rows=min(500, rng.r1 - r0 + 1), cols=rng.c1 - rng.c0 + 1))
        for cell in win.cells:
            if (cell.r, cell.c) == (rng.r0, rng.c0):
                continue
            if cell.v is None and cell.f is None:
                continue
            if isinstance(cell.v, StrValue) and cell.v.s == "" and cell.f is None:
                continue
            held += 1
            edits.append(CellEdit(r=cell.r, c=cell.c))
    if held and not clear:
        raise GridoraEngineError("operation_conflict", "merge.would_clear", f"{held} cells hold values that merging would remove.")
    return edits
