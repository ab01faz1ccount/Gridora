"""Shapes and pictures laid over a sheet (Excel: Insert, Shapes / Pictures)."""

from __future__ import annotations

import re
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

router = APIRouter(tags=["shapes"])
Ctx = Annotated[AuthContext, Depends(auth)]
Db = Annotated[AsyncSession, Depends(get_db)]

KEY = "shapes"
MAX_SHAPES = 100
MAX_PICTURE = 450_000  # about 330 KB of image
MAX_TOTAL_PICTURES = 3_000_000


class Shape(BaseModel):
    id: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    kind: Literal["rect", "ellipse", "line", "arrow", "picture"]
    r: int = Field(ge=0, le=1_048_575)  # the cell it is anchored to
    c: int = Field(ge=0, le=16_383)
    dx: int = Field(default=0, ge=-4000, le=4000)
    dy: int = Field(default=0, ge=-4000, le=4000)
    w: int = Field(default=160, ge=8, le=2000)
    h: int = Field(default=100, ge=8, le=2000)
    fill: str = Field(default="#dbeafe", pattern=r"^(#[0-9a-fA-F]{6}|none)$")
    stroke: str = Field(default="#1a5fb4", pattern=r"^#[0-9a-fA-F]{6}$")
    width: int = Field(default=2, ge=1, le=12)
    data: str = Field(default="", max_length=MAX_PICTURE)  # a picture: "data:image/..."

    @model_validator(mode="after")
    def _picture_only(self) -> Shape:
        if self.kind == "picture":
            if not re.match(r"^data:image/(png|jpeg|gif|webp);base64,[A-Za-z0-9+/=]+$", self.data):
                raise ValueError("a picture needs PNG, JPEG, GIF or WebP data")
        elif self.data:
            raise ValueError("only a picture carries image data")
        return self


class Shapes(BaseModel):
    shapes: list[Shape] = Field(max_length=MAX_SHAPES)
    rev: str | None = None  # sent back: the list as it is on the server now
    base_rev: str | None = None  # received: the rev this save was made from
    base_seq: int | None = None  # received: the history head the client has seen
    history_entry: HistoryEntry | None = None  # sent back: the entry this save made

    @model_validator(mode="after")
    def _not_too_heavy(self) -> Shapes:
        if sum(len(x.data) for x in self.shapes) > MAX_TOTAL_PICTURES:
            raise ValueError("the pictures on a sheet are too big together")
        return self


def _mine(raw: list[dict[str, Any]], sheet_id: str) -> list[Shape]:
    return [
        Shape.model_validate({k: v for k, v in x.items() if k != "sheet_id"})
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


@router.get("/workbooks/{id}/sheets/{sheet_id}/shapes", response_model=Envelope[Shapes])
async def list_shapes(
    id: str, sheet_id: str, request: Request, ctx: Ctx, db: Db
) -> Envelope[Shapes]:
    row = await _row(request, ctx, db, id, sheet_id, lock=False)
    items = _mine(cast("list[dict[str, Any]]", row.meta_json.get(KEY, [])), sheet_id)
    return ok(request, Shapes(shapes=items, rev=rev_of(items)))


@router.put("/workbooks/{id}/sheets/{sheet_id}/shapes", response_model=Envelope[Shapes])
async def put_shapes(
    id: str, sheet_id: str, body: Shapes, request: Request, ctx: Ctx, db: Db
) -> Envelope[Shapes]:
    """Replace the sheet's shapes and pictures (page content, not cell history)."""
    row = await _row(request, ctx, db, id, sheet_id)
    check_rev(
        body.base_rev, _mine(cast("list[dict[str, Any]]", row.meta_json.get(KEY, [])), sheet_id)
    )
    entry = await history_service.apply_page_items(
        db,
        request.app.state.copies,
        row,
        sheet_id,
        "shapes",
        [x.model_dump() for x in body.shapes],
        body.base_seq,
    )
    await db.commit()
    return ok(request, Shapes(shapes=body.shapes, rev=rev_of(body.shapes), history_entry=entry))
