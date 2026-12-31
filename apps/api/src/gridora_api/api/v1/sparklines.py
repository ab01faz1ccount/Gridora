"""Sparklines: a tiny chart in a cell, drawn from a row or column of values."""

from __future__ import annotations

from typing import Annotated, Any, Literal, cast

from fastapi import APIRouter, Depends, Request
from gridora_contracts.models import HistoryEntry
from pydantic import BaseModel, Field, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.envelope import Envelope, ok
from ...core.errors import DomainError
from ...db.models import WorkbookRow
from ...db.repos.owned import get_owned
from ...db.session import get_db
from ...services import history as history_service
from ...services import workbooks as wb_service
from ...services.auth import AuthContext
from ...services.page_items import check_rev, rev_of
from ..deps import auth

router = APIRouter(tags=["sparklines"])
Ctx = Annotated[AuthContext, Depends(auth)]
Db = Annotated[AsyncSession, Depends(get_db)]

KEY = "sparklines"
MAX_ITEMS = 200
MAX_POINTS = 500


class Sparkline(BaseModel):
    id: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    r: int = Field(ge=0, le=1_048_575)  # the cell it is drawn in
    c: int = Field(ge=0, le=16_383)
    r0: int = Field(ge=0, le=1_048_575)  # the values it shows: one row or one column
    c0: int = Field(ge=0, le=16_383)
    r1: int = Field(ge=0, le=1_048_575)
    c1: int = Field(ge=0, le=16_383)
    kind: Literal["line", "column", "winloss"] = "line"
    color: str = Field(default="#1a5fb4", pattern=r"^#[0-9a-fA-F]{6}$")

    @model_validator(mode="after")
    def _one_line(self) -> Sparkline:
        if self.r1 < self.r0 or self.c1 < self.c0:
            raise ValueError("the range must run forwards")
        if self.r1 != self.r0 and self.c1 != self.c0:
            raise ValueError("the range must be a single row or a single column")
        if (self.r1 - self.r0 + 1) * (self.c1 - self.c0 + 1) > MAX_POINTS:
            raise ValueError("too many values")
        return self


class Sparklines(BaseModel):
    sparklines: list[Sparkline] = Field(max_length=MAX_ITEMS)
    rev: str | None = None  # sent back: the list as it is on the server now
    base_rev: str | None = None  # received: the rev this save was made from
    base_seq: int | None = None  # received: the history head the client has seen
    history_entry: HistoryEntry | None = None  # sent back: the entry this save made


def _mine(raw: list[dict[str, Any]], sheet_id: str) -> list[Sparkline]:
    return [
        Sparkline.model_validate({k: v for k, v in x.items() if k != "sheet_id"})
        for x in raw
        if x["sheet_id"] == sheet_id
    ]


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


@router.get("/workbooks/{id}/sheets/{sheet_id}/sparklines", response_model=Envelope[Sparklines])
async def list_sparklines(
    id: str, sheet_id: str, request: Request, ctx: Ctx, db: Db
) -> Envelope[Sparklines]:
    row = await _row(request, ctx, db, id, sheet_id, lock=False)
    items = _mine(cast("list[dict[str, Any]]", row.meta_json.get(KEY, [])), sheet_id)
    return ok(request, Sparklines(sparklines=items, rev=rev_of(items)))


@router.put("/workbooks/{id}/sheets/{sheet_id}/sparklines", response_model=Envelope[Sparklines])
async def put_sparklines(
    id: str, sheet_id: str, body: Sparklines, request: Request, ctx: Ctx, db: Db
) -> Envelope[Sparklines]:
    """Replace the sheet's sparklines. They are part of the page, not of the cell history."""
    row = await _row(request, ctx, db, id, sheet_id)
    check_rev(
        body.base_rev, _mine(cast("list[dict[str, Any]]", row.meta_json.get(KEY, [])), sheet_id)
    )
    entry = await history_service.apply_page_items(
        db,
        request.app.state.copies,
        row,
        sheet_id,
        "sparklines",
        [x.model_dump() for x in body.sparklines],
        body.base_seq,
    )
    await db.commit()
    return ok(
        request,
        Sparklines(sparklines=body.sparklines, rev=rev_of(body.sparklines), history_entry=entry),
    )
