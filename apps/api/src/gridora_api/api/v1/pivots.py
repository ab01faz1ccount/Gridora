"""Pivot reports: a saved definition (source range, fields, calculations) that fills a sheet area.

The definition lives in the workbook row's metadata. "Refresh" reads the source cells, computes
the table and writes only the cells that changed, as one history entry, so undo works and an
unchanged result adds nothing to the history."""

from __future__ import annotations

from typing import Annotated, Any, Literal, cast

from fastapi import APIRouter, Depends, Request
from gridora_contracts.models import (
    BoolValue,
    Cell,
    CellEdit,
    CellEditRequest,
    CellsChangedResult,
    CellValue,
    DateValue,
    ErrorDetail,
    NumValue,
    Range,
    StrValue,
)
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from ...core.envelope import Envelope, ok
from ...core.errors import DomainError
from ...db.models import WorkbookRow
from ...db.repos.owned import get_owned
from ...db.session import get_db
from ...services import history as history_service
from ...services import operations as ops_service
from ...services import pivot_report as pr
from ...services import workbooks as wb_service
from ...services.auth import AuthContext
from ..deps import auth

router = APIRouter(tags=["pivots"])
Ctx = Annotated[AuthContext, Depends(auth)]
Db = Annotated[AsyncSession, Depends(get_db)]

KEY = "pivots"
MAX_ITEMS = 50
MAX_SOURCE_ROWS = 200_001
MAX_SOURCE_COLS = 100
MAX_OUT_CELLS = history_service.MAX_EDITS_PER_REQUEST  # what one edit can write
MAX_LABELS = 300


class FieldIn(BaseModel):
    field: int = Field(ge=0, lt=MAX_SOURCE_COLS)
    group: Literal["year", "month", "yearmonth"] | None = None


class ValueIn(BaseModel):
    field: int = Field(ge=0, lt=MAX_SOURCE_COLS)
    fn: Literal["sum", "avg", "count", "min", "max"] = "sum"


class FilterIn(BaseModel):
    field: int = Field(ge=0, lt=MAX_SOURCE_COLS)
    keep: list[str] = Field(max_length=2000)


class Pivot(BaseModel):
    id: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(default="", max_length=60)
    r0: int = Field(ge=0, le=1_048_575)  # the source, header row first
    c0: int = Field(ge=0, le=16_383)
    r1: int = Field(ge=0, le=1_048_575)
    c1: int = Field(ge=0, le=16_383)
    out_r: int = Field(ge=0, le=1_048_575)  # top-left cell of the result
    out_c: int = Field(ge=0, le=16_383)
    out_r1: int | None = Field(default=None, ge=0, le=1_048_575)  # what the last refresh filled
    out_c1: int | None = Field(default=None, ge=0, le=16_383)
    rows: list[FieldIn] = Field(default_factory=list, max_length=4)
    cols: list[FieldIn] = Field(default_factory=list, max_length=2)
    values: list[ValueIn] = Field(default_factory=list, max_length=6)
    filters: list[FilterIn] = Field(default_factory=list, max_length=10)
    total_rows: bool = True
    total_cols: bool = True
    auto: bool = True

    @model_validator(mode="after")
    def _shape(self) -> Pivot:
        if self.r1 <= self.r0 or self.c1 < self.c0:
            raise ValueError("the source needs a header row and at least one data row")
        if self.r1 - self.r0 + 1 > MAX_SOURCE_ROWS or self.c1 - self.c0 + 1 > MAX_SOURCE_COLS:
            raise ValueError("the source is too large")
        width = self.c1 - self.c0 + 1
        for f in (*self.rows, *self.cols, *self.values, *self.filters):
            if cast("Any", f).field >= width:
                raise ValueError("a field is outside the source")
        used = [f.field for f in (*self.rows, *self.cols)]
        if len(used) != len(set(used)):
            raise ValueError("a field can be used once as a row or column")
        return self


class Pivots(BaseModel):
    pivots: list[Pivot] = Field(max_length=MAX_ITEMS)


class RefreshRequest(BaseModel):
    base_seq: int
    grand: str = Field(default="Total", max_length=40)
    blank: str = Field(default="(blank)", max_length=40)
    months: list[str] = Field(
        default_factory=list, max_length=12
    )  # the 12 Jalali month names, for date groups


class RefreshResult(BaseModel):
    changed: bool
    pivot: Pivot
    result: CellsChangedResult | None = None


class FieldInfo(BaseModel):
    index: int
    name: str
    kind: Literal["number", "text", "date", "mixed", "empty"]
    labels: list[str]  # the distinct values (for the filter), at most MAX_LABELS
    more: bool


class SourceRequest(BaseModel):
    r0: int = Field(ge=0, le=1_048_575)
    c0: int = Field(ge=0, le=16_383)
    r1: int = Field(ge=0, le=1_048_575)
    c1: int = Field(ge=0, le=16_383)
    blank: str = Field(default="(blank)", max_length=40)


class FieldList(BaseModel):
    fields: list[FieldInfo]
    rows: int


def _bad(code: str, message: str) -> DomainError:
    return DomainError("validation_failed", details=[ErrorDetail(code=code, message=message)])


def _plain(cell: Cell | None) -> Any:
    v = cell.v if cell else None
    if isinstance(v, NumValue):
        return float(v.n)
    if isinstance(v, StrValue):
        return v.s
    if isinstance(v, BoolValue):
        return v.b
    if isinstance(v, DateValue):
        return pr.Day(v.iso)
    return None  # errors and empty cells count as blank


def _mine(raw: list[dict[str, Any]], sheet_id: str) -> list[Pivot]:
    return [
        Pivot.model_validate({k: v for k, v in x.items() if k != "sheet_id"})
        for x in raw
        if x["sheet_id"] == sheet_id
    ]


def _inside(p: Pivot, r0: int, c0: int, r1: int, c1: int) -> bool:
    return not (r1 < p.r0 or r0 > p.r1 or c1 < p.c0 or c0 > p.c1)


async def _row(
    request: Request,
    ctx: AuthContext,
    db: AsyncSession,
    id: str,
    sheet_id: str,
    *,
    lock: bool = True,
) -> Any:
    row = (
        await history_service.lock_workbook(db, ctx.user.id, id)
        if lock
        else await get_owned(db, WorkbookRow, ctx.user.id, id)  # reading blocks nobody
    )
    if sheet_id not in {s.id for s in wb_service.workbook_meta(row).sheets}:
        raise DomainError("not_found")
    return row


@router.get("/workbooks/{id}/sheets/{sheet_id}/pivots", response_model=Envelope[Pivots])
async def list_pivots(
    id: str, sheet_id: str, request: Request, ctx: Ctx, db: Db
) -> Envelope[Pivots]:
    row = await _row(request, ctx, db, id, sheet_id, lock=False)
    return ok(
        request,
        Pivots(pivots=_mine(cast("list[dict[str, Any]]", row.meta_json.get(KEY, [])), sheet_id)),
    )


@router.put("/workbooks/{id}/sheets/{sheet_id}/pivots", response_model=Envelope[Pivots])
async def put_pivots(
    id: str, sheet_id: str, body: Pivots, request: Request, ctx: Ctx, db: Db
) -> Envelope[Pivots]:
    """Replace the sheet's pivot definitions. The result cells are written by refresh, not here."""
    row = await _row(request, ctx, db, id, sheet_id)
    stored = {
        x.id: x for x in _mine(cast("list[dict[str, Any]]", row.meta_json.get(KEY, [])), sheet_id)
    }
    for i, p in enumerate(body.pivots):
        was = stored.get(p.id)
        if was is not None and (was.out_r, was.out_c) != (p.out_r, p.out_c):
            # moved: nothing at the new place belongs to it yet
            p = body.pivots[i] = p.model_copy(update={"out_r1": None, "out_c1": None})
        if (
            p.out_r1 is not None
            and p.out_c1 is not None
            and (p.out_r1 < p.out_r or p.out_c1 < p.out_c)
        ):
            raise _bad("pivot.bad_extent", "the result area must run forwards")
        if _inside(p, p.out_r, p.out_c, p.out_r, p.out_c):
            raise _bad("pivot.output_in_source", "the result must start outside the source range")
    others = [
        x
        for x in cast("list[dict[str, Any]]", row.meta_json.get(KEY, []))
        if x["sheet_id"] != sheet_id
    ]
    meta = dict(row.meta_json)
    meta[KEY] = [*others, *({**b.model_dump(), "sheet_id": sheet_id} for b in body.pivots)]
    row.meta_json = meta
    await db.commit()
    return ok(request, body)


@router.post("/workbooks/{id}/sheets/{sheet_id}/pivots/fields", response_model=Envelope[FieldList])
async def source_fields(
    id: str, sheet_id: str, body: SourceRequest, request: Request, ctx: Ctx, db: Db
) -> Envelope[FieldList]:
    """The columns of a source range (names, kind, distinct values) for the field list."""
    if body.r1 <= body.r0 or body.c1 < body.c0:
        raise _bad("pivot.bad_source", "pick a range with a header row and data rows")
    if body.r1 - body.r0 + 1 > MAX_SOURCE_ROWS or body.c1 - body.c0 + 1 > MAX_SOURCE_COLS:
        raise _bad("pivot.too_large", "the source range is too large")
    row = await _row(request, ctx, db, id, sheet_id)
    st = request.app.state
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    exec_ctx = ops_service.exec_context(st.services, row, entry)
    rng = Range(sheet_id=sheet_id, r0=body.r0, c0=body.c0, r1=body.r1, c1=body.c1)
    grid = await st.copies.call(entry, exec_ctx.read_range, rng)
    out: list[FieldInfo] = []
    for j in range(body.c1 - body.c0 + 1):
        name = pr.label(_plain(grid[0][j]), "") or f"#{j + 1}"
        vals = [_plain(grid[i][j]) for i in range(1, len(grid))]
        kinds: set[str] = {
            "date"
            if isinstance(v, str) and pr.jalali(v) and len(v) >= 10 and v[4] == "-"
            else ("number" if isinstance(v, float) else "text")
            for v in vals
            if v is not None and v != ""
        }
        kind: Literal["number", "text", "date", "mixed", "empty"] = (
            "empty" if not kinds else cast("Any", next(iter(kinds))) if len(kinds) == 1 else "mixed"
        )
        labels = sorted({pr.label(v, body.blank) for v in vals}, key=pr.natural)
        out.append(
            FieldInfo(
                index=j,
                name=name,
                kind=kind,
                labels=labels[:MAX_LABELS],
                more=len(labels) > MAX_LABELS,
            )
        )
    return ok(request, FieldList(fields=out, rows=len(grid) - 1))


@router.post(
    "/workbooks/{id}/sheets/{sheet_id}/pivots/{pivot_id}/refresh",
    response_model=Envelope[RefreshResult],
)
async def refresh_pivot(
    id: str, sheet_id: str, pivot_id: str, body: RefreshRequest, request: Request, ctx: Ctx, db: Db
) -> Envelope[RefreshResult]:
    row = await _row(request, ctx, db, id, sheet_id)
    raw = cast("list[dict[str, Any]]", row.meta_json.get(KEY, []))
    found = [x for x in raw if x["sheet_id"] == sheet_id and x["id"] == pivot_id]
    if not found:
        raise DomainError("not_found")
    p = Pivot.model_validate({k: v for k, v in found[0].items() if k != "sheet_id"})
    if not p.values:
        raise _bad("pivot.no_values", "add at least one value to calculate")
    st = request.app.state
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    exec_ctx = ops_service.exec_context(st.services, row, entry)
    src = Range(sheet_id=sheet_id, r0=p.r0, c0=p.c0, r1=p.r1, c1=p.c1)
    grid = await st.copies.call(entry, exec_ctx.read_range, src)
    spec = pr.Spec(
        rows=tuple(pr.Field(f.field, f.group) for f in p.rows),
        cols=tuple(pr.Field(f.field, f.group) for f in p.cols),
        values=tuple(pr.ValueSpec(v.field, v.fn) for v in p.values),
        filters=tuple(pr.Filter(f.field, frozenset(f.keep)) for f in p.filters),
        total_rows=p.total_rows,
        total_cols=p.total_cols,
    )

    def calculate() -> list[list[pr.Scalar]]:
        header = [pr.label(_plain(c), "") or f"#{j + 1}" for j, c in enumerate(grid[0])]
        data = [[_plain(c) for c in line] for line in grid[1:]]
        return pr.build(
            header,
            data,
            spec,
            grand=body.grand,
            blank=body.blank,
            months=tuple(body.months) if len(body.months) == 12 else (),
            max_cells=MAX_OUT_CELLS,
        )

    too_large = _bad(
        "pivot.result_too_large", "the result would be too large; use fewer fields or a filter"
    )
    try:
        table = await run_in_threadpool(calculate)  # never on the event loop: others keep working
    except pr.TooLarge:
        raise too_large from None
    h, w = len(table), max(len(x) for x in table)
    if h * w > MAX_OUT_CELLS:
        raise too_large
    new = (p.out_r, p.out_c, p.out_r + h - 1, p.out_c + w - 1)
    if _inside(p, *new):
        raise _bad("pivot.output_in_source", "the result would overlap the source range")
    filled = (  # what the last refresh wrote; cells outside it are not the pivot's own
        (p.out_r, p.out_c, p.out_r1, p.out_c1)
        if p.out_r1 is not None and p.out_c1 is not None
        else None
    )
    old = filled or new
    area = Range(
        sheet_id=sheet_id,
        r0=min(new[0], old[0]),
        c0=min(new[1], old[1]),
        r1=max(new[2], old[2]),
        c1=max(new[3], old[3]),
    )
    if _inside(p, area.r0, area.c0, area.r1, area.c1):
        raise _bad("pivot.output_in_source", "the result would overlap the source range")
    current = await st.copies.call(entry, exec_ctx.read_range, area)
    edits: list[CellEdit] = []
    for i in range(area.r1 - area.r0 + 1):
        for j in range(area.c1 - area.c0 + 1):
            r, c = area.r0 + i, area.c0 + j
            inside_new = new[0] <= r <= new[2] and new[1] <= c <= new[3]
            want = (
                table[r - new[0]][c - new[1]]
                if inside_new and c - new[1] < len(table[r - new[0]])
                else None
            )
            if want == "":
                want = None
            have = _plain(current[i][j])
            if (have is None and want is None) or (have == want and type(have) is type(want)):
                continue
            cur = current[i][j]
            if cur is not None and cur.f:
                raise _bad(
                    "pivot.output_has_formula", "the result area contains a formula; move the pivot"
                )
            own = filled is not None and (
                filled[0] <= r <= filled[2] and filled[1] <= c <= filled[3]
            )
            if not own and cur is not None and cur.v is not None:
                raise _bad(
                    "pivot.output_not_empty",
                    "the result would write over other data; clear it or move the pivot",
                )
            val: CellValue | None = (
                None
                if want is None
                else NumValue(k="num", n=float(want))
                if isinstance(want, float)
                else StrValue(k="str", s=str(want))
            )
            edits.append(CellEdit(r=r, c=c, value=val))
    p2 = p.model_copy(update={"out_r1": new[2], "out_c1": new[3]})
    meta = dict(row.meta_json)
    meta[KEY] = [
        {**p2.model_dump(), "sheet_id": sheet_id}
        if (x["sheet_id"] == sheet_id and x["id"] == pivot_id)
        else x
        for x in raw
    ]
    row.meta_json = meta
    if not edits:
        await db.commit()
        return ok(request, RefreshResult(changed=False, pivot=p2))
    result = await history_service.apply_edits(
        db,
        st.services,
        st.copies,
        row,
        entry,
        sheet_id,
        CellEditRequest(base_seq=body.base_seq, edits=edits),
    )
    return ok(request, RefreshResult(changed=True, pivot=p2, result=result))
