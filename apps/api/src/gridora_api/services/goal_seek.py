"""Goal Seek (what-if): find the value of one input cell that makes a formula cell reach a goal.

The search runs on the open working copy under its lock and leaves it exactly as it was: the input
cell gets trial values while the engine recalculates, then its original content is written back.
Nothing is recorded in the history; the person applies the answer with an ordinary edit."""

from __future__ import annotations

import math
import uuid
from typing import Any

from gridora_contracts.models import Cell, CellValue, ErrorDetail, NumValue, Range
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.errors import DomainError
from ..db.models import WorkbookRow
from ..db.repos.owned import get_owned
from . import operations as ops_service
from . import workbooks as wb_service

MAX_ITERATIONS = 100


class CellRef(BaseModel):
    r: int = Field(ge=0, le=1_048_575)
    c: int = Field(ge=0, le=16_383)


class GoalSeekRequest(BaseModel):
    sheet_id: str
    target: CellRef  # the cell with the formula
    goal: float
    changing: CellRef  # the cell the search may change: a plain number, not a formula


class GoalSeekResult(BaseModel):
    found: bool
    value: float  # the best input value found
    result: float  # what the target cell shows with that input
    iterations: int


def _bad(code: str, message: str) -> DomainError:
    return DomainError("validation_failed", details=[ErrorDetail(code=code, message=message)])


def _number(cell: Cell | None) -> float | None:
    v = cell.v if cell else None
    return float(v.n) if isinstance(v, NumValue) else None


def solve(
    evaluate: Any, start: float, goal: float, *, tol_rel: float = 1e-9
) -> tuple[bool, float, float, int]:
    """Secant search; `evaluate(x)` gives the target value. Returns (found, x, y, n)."""
    tol = tol_rel * max(1.0, abs(goal))
    n = 0

    def gap(x: float) -> tuple[float, float]:
        nonlocal n
        n += 1
        y = float(evaluate(x))
        return y, y - goal

    x0 = start
    y0, g0 = gap(x0)
    best = (abs(g0), x0, y0)
    if abs(g0) <= tol:
        return True, x0, y0, n
    x1 = x0 + max(abs(x0) * 0.1, 1.0)
    y1, g1 = gap(x1)
    if abs(g1) < best[0]:
        best = (abs(g1), x1, y1)
    while n < MAX_ITERATIONS and abs(g1) > tol:
        if g1 == g0:  # flat here: jump away
            x2 = x1 + max(abs(x1), 1.0) * (1.5 if n % 2 else -1.5)
        else:
            x2 = x1 - g1 * (x1 - x0) / (g1 - g0)
        if not math.isfinite(x2) or abs(x2) > 1e15:
            break
        x0, g0 = x1, g1
        x1 = x2
        y1, g1 = gap(x1)
        if abs(g1) < best[0]:
            best = (abs(g1), x1, y1)
    return abs(best[0]) <= tol, best[1], best[2], n


async def seek(
    db: AsyncSession, st: Any, owner_id: uuid.UUID, doc_id: str, req: GoalSeekRequest
) -> GoalSeekResult:
    row = await get_owned(db, WorkbookRow, owner_id, doc_id)
    if req.sheet_id not in {s["id"] for s in row.meta_json.get("sheets", [])}:
        raise DomainError("not_found")
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    ctx = ops_service.exec_context(st.services, row, entry)

    def one(ref: CellRef) -> Range:
        return Range(sheet_id=req.sheet_id, r0=ref.r, c0=ref.c, r1=ref.r, c1=ref.c)

    def run() -> GoalSeekResult:
        target, changing = one(req.target), one(req.changing)
        if (req.target.r, req.target.c) == (req.changing.r, req.changing.c):
            raise _bad("goal_seek.same_cell", "the two cells must differ")
        t_cell = ctx.read_range(target)[0][0]
        c_cell = ctx.read_range(changing)[0][0]
        if t_cell is None or not t_cell.f:
            raise _bad("goal_seek.target_not_formula", "the target cell must hold a formula")
        if c_cell is not None and c_cell.f:
            raise _bad("goal_seek.changing_is_formula", "the changing cell must be a number")
        start = _number(c_cell)
        if start is None and c_cell is not None and c_cell.v is not None:
            raise _bad("goal_seek.changing_not_number", "the changing cell must be a number")
        original: CellValue | None = c_cell.v if c_cell else None

        def evaluate(x: float) -> float:
            ctx.write_range(changing, [[NumValue(k="num", n=x)]])
            got = _number(ctx.read_range(target)[0][0])
            if got is None or not math.isfinite(got):
                raise _bad("goal_seek.target_not_number", "the formula gives no number here")
            return got

        try:
            found, x, y, n = solve(evaluate, 1.0 if start is None else start, req.goal)
        finally:
            ctx.write_range(changing, [[original]])  # leave the sheet as it was, whatever happened
        return GoalSeekResult(found=found, value=x, result=y, iterations=n)

    result: GoalSeekResult = await st.copies.call(entry, run)
    return result
