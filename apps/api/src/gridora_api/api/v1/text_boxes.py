"""Text boxes: free text laid over a sheet, where there is no cell (Excel: Insert, Text Box)."""

from __future__ import annotations

from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, Request
from gridora_contracts.models import HistoryEntry
from pydantic import BaseModel, Field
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

router = APIRouter(tags=["text-boxes"])
Ctx = Annotated[AuthContext, Depends(auth)]
Db = Annotated[AsyncSession, Depends(get_db)]

KEY = "text_boxes"
MAX_BOXES = 100


class TextBox(BaseModel):
    id: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    r: int = Field(ge=0, le=1_048_575)  # the cell the box is anchored to
    c: int = Field(ge=0, le=16_383)
    dx: int = Field(default=0, ge=-4000, le=4000)  # offset from that cell's corner, px
    dy: int = Field(default=0, ge=-4000, le=4000)
    w: int = Field(default=200, ge=40, le=2000)
    h: int = Field(default=60, ge=24, le=2000)
    text: str = Field(default="", max_length=2000)
    size: int = Field(default=14, ge=8, le=72)
    bold: bool = False
    color: str = Field(default="#000000", pattern=r"^#[0-9a-fA-F]{6}$")


class TextBoxes(BaseModel):
    boxes: list[TextBox] = Field(max_length=MAX_BOXES)
    rev: str | None = None  # sent back: the list as it is on the server now
    base_rev: str | None = None  # received: the rev this save was made from
    base_seq: int | None = None  # received: the history head the client has seen
    history_entry: HistoryEntry | None = None  # sent back: the entry this save made


def _mine(raw: list[dict[str, Any]], sheet_id: str) -> list[TextBox]:
    return [
        TextBox.model_validate({k: v for k, v in x.items() if k != "sheet_id"})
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


@router.get("/workbooks/{id}/sheets/{sheet_id}/text-boxes", response_model=Envelope[TextBoxes])
async def list_boxes(
    id: str, sheet_id: str, request: Request, ctx: Ctx, db: Db
) -> Envelope[TextBoxes]:
    row = await _row(request, ctx, db, id, sheet_id, lock=False)
    items = _mine(cast("list[dict[str, Any]]", row.meta_json.get(KEY, [])), sheet_id)
    return ok(request, TextBoxes(boxes=items, rev=rev_of(items)))


@router.put("/workbooks/{id}/sheets/{sheet_id}/text-boxes", response_model=Envelope[TextBoxes])
async def put_boxes(
    id: str, sheet_id: str, body: TextBoxes, request: Request, ctx: Ctx, db: Db
) -> Envelope[TextBoxes]:
    """Replace the sheet's text boxes. They are part of the page, not of the cell history."""
    row = await _row(request, ctx, db, id, sheet_id)
    check_rev(
        body.base_rev, _mine(cast("list[dict[str, Any]]", row.meta_json.get(KEY, [])), sheet_id)
    )
    entry = await history_service.apply_page_items(
        db,
        request.app.state.copies,
        row,
        sheet_id,
        "text_boxes",
        [x.model_dump() for x in body.boxes],
        body.base_seq,
    )
    await db.commit()
    return ok(request, TextBoxes(boxes=body.boxes, rev=rev_of(body.boxes), history_entry=entry))
