"""Prices read from a link: add one to a cell, update them all, remove one."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated, Any, Literal

import httpx
from fastapi import APIRouter, Depends, Query, Request
from gridora_contracts.models import CellEditRequest, CellsChangedResult
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.envelope import Envelope, ok
from ...core.errors import DomainError
from ...db.models import WorkbookRow
from ...db.repos.owned import get_owned
from ...db.session import get_db
from ...services import history as history_service
from ...services import price_links as links
from ...services import workbooks as wb_service
from ...services.auth import AuthContext
from ...services.price_scrape import make_client
from ..deps import auth

router = APIRouter(tags=["price-links"])
Ctx = Annotated[AuthContext, Depends(auth)]
Db = Annotated[AsyncSession, Depends(get_db)]


class PriceLink(BaseModel):
    r: int
    c: int
    url: str
    unit: Literal["rial", "toman"] | None = None
    price: float | None = None
    checked_at: str | None = None


class PriceLinks(BaseModel):
    links: list[PriceLink]


class AddLinkRequest(BaseModel):
    base_seq: int
    r: int = Field(ge=0)
    c: int = Field(ge=0)
    url: str = Field(min_length=8, max_length=2000)
    unit: Literal["rial", "toman"] | None = None  # the person's answer when the page does not say


class RefreshRequest(BaseModel):
    base_seq: int


class RefreshItem(BaseModel):
    r: int
    c: int
    ok: bool
    price: float | None = None
    error: str | None = None


class RefreshResult(BaseModel):
    items: list[RefreshItem]
    result: CellsChangedResult | None = None


class AddResult(BaseModel):
    link: PriceLink
    result: CellsChangedResult


def _out(x: dict[str, Any]) -> PriceLink:
    return PriceLink(
        r=x["r"],
        c=x["c"],
        url=x["url"],
        unit=x.get("unit"),
        price=x.get("price"),
        checked_at=x.get("checked_at"),
    )


def _client(request: Request) -> httpx.AsyncClient:
    make = getattr(request.app.state, "price_client", None)
    return make() if make else make_client()


def _resolve(request: Request) -> bool:
    return bool(getattr(request.app.state, "price_resolve", True))


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


async def _look(
    request: Request, ctx: AuthContext, db: AsyncSession, id: str, sheet_id: str
) -> WorkbookRow:
    """The workbook WITHOUT locking it: reads, and checks made before going to the internet."""
    if not request.app.state.settings.price_links:
        raise links.error("price.disabled")
    row = await get_owned(db, WorkbookRow, ctx.user.id, id)
    if sheet_id not in {s.id for s in wb_service.workbook_meta(row).sheets}:
        raise DomainError("not_found")
    return row


async def _open(
    request: Request, ctx: AuthContext, db: AsyncSession, id: str, sheet_id: str
) -> Any:
    st = request.app.state
    row = await history_service.lock_workbook(db, ctx.user.id, id)
    if sheet_id not in {s.id for s in wb_service.workbook_meta(row).sheets}:
        raise DomainError("not_found")
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    return st, row, entry


@router.get("/workbooks/{id}/sheets/{sheet_id}/price-links", response_model=Envelope[PriceLinks])
async def list_links(
    id: str, sheet_id: str, request: Request, ctx: Ctx, db: Db
) -> Envelope[PriceLinks]:
    row = await get_owned(db, WorkbookRow, ctx.user.id, id)
    if sheet_id not in {s.id for s in wb_service.workbook_meta(row).sheets}:
        raise DomainError("not_found")
    return ok(request, PriceLinks(links=[_out(x) for x in links.links_of(row, sheet_id)]))


@router.put("/workbooks/{id}/sheets/{sheet_id}/price-links", response_model=Envelope[AddResult])
async def add_link(
    id: str, sheet_id: str, body: AddLinkRequest, request: Request, ctx: Ctx, db: Db
) -> Envelope[AddResult]:
    """Read the price at the link, put it (rial) in the cell as one undoable edit."""
    await _look(request, ctx, db, id, sheet_id)
    await db.commit()  # nothing is locked or held while the page is fetched
    async with _client(request) as client:
        got = await links.read_price(body.url, body.unit, client, resolve=_resolve(request))
    st, row, entry = await _open(request, ctx, db, id, sheet_id)
    link = {
        "sheet_id": sheet_id,
        "r": body.r,
        "c": body.c,
        "url": body.url.strip(),
        "unit": body.unit,
        "price": float(got.rial),
        "checked_at": _now(),
    }
    links.put_link(row, link)  # saved by the same commit as the edit
    result = await history_service.apply_edits(
        db,
        st.services,
        st.copies,
        row,
        entry,
        sheet_id,
        CellEditRequest(base_seq=body.base_seq, edits=[links.price_edit(body.r, body.c, got.rial)]),
    )
    return ok(request, AddResult(link=_out(link), result=result))


@router.delete("/workbooks/{id}/sheets/{sheet_id}/price-links", response_model=Envelope[PriceLinks])
async def remove_link(
    id: str,
    sheet_id: str,
    request: Request,
    ctx: Ctx,
    db: Db,
    r: Annotated[int, Query(ge=0)],
    c: Annotated[int, Query(ge=0)],
) -> Envelope[PriceLinks]:
    """Forget the link; the cell keeps the price it has."""
    row = await history_service.lock_workbook(db, ctx.user.id, id)
    if sheet_id not in {s.id for s in wb_service.workbook_meta(row).sheets}:
        raise DomainError("not_found")
    links.remove_link(row, sheet_id, r, c)
    await db.commit()
    return ok(request, PriceLinks(links=[_out(x) for x in links.links_of(row, sheet_id)]))


@router.post(
    "/workbooks/{id}/sheets/{sheet_id}/price-links/refresh", response_model=Envelope[RefreshResult]
)
async def refresh(
    id: str, sheet_id: str, body: RefreshRequest, request: Request, ctx: Ctx, db: Db
) -> Envelope[RefreshResult]:
    """Update the price of every link of the sheet: one history entry; the ones that
    failed keep their old price and say why."""
    mine = links.links_of(await _look(request, ctx, db, id, sheet_id), sheet_id)
    await db.commit()  # nothing is locked or held while the pages are fetched
    async with _client(request) as client:
        done = await links.read_many(mine, client, resolve=_resolve(request))
    st, row, entry = await _open(request, ctx, db, id, sheet_id)
    # a link removed or changed while we were reading is left alone
    now = {(x["r"], x["c"]): x["url"] for x in links.links_of(row, sheet_id)}
    done = [(x, got) for x, got in done if now.get((x["r"], x["c"])) == x["url"]]
    items: list[RefreshItem] = []
    edits = []
    for x, got in done:
        if isinstance(got, DomainError):
            items.append(RefreshItem(r=x["r"], c=x["c"], ok=False, error=got.details[0].code))
            continue
        edits.append(links.price_edit(x["r"], x["c"], got.rial))
        x.update(price=float(got.rial), checked_at=_now())
        links.put_link(row, x)
        items.append(RefreshItem(r=x["r"], c=x["c"], ok=True, price=float(got.rial)))
    result = None
    if not edits:
        await db.commit()
    else:
        result = await history_service.apply_edits(
            db,
            st.services,
            st.copies,
            row,
            entry,
            sheet_id,
            CellEditRequest(base_seq=body.base_seq, edits=edits),
        )
    return ok(request, RefreshResult(items=items, result=result))
