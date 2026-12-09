"""Share links, owner side: make one, list the live ones, revoke one."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from gridora_contracts.models import CreateShareRequest, ShareCreated, ShareLink
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.envelope import Envelope, ok
from ...db.models import WorkbookRow
from ...db.repos.owned import get_owned
from ...db.session import get_db
from ...services import shares as share_service
from ...services.auth import AuthContext
from ..deps import auth

router = APIRouter(tags=["shares"])
Ctx = Annotated[AuthContext, Depends(auth)]
Db = Annotated[AsyncSession, Depends(get_db)]


@router.post("/workbooks/{id}/shares", response_model=Envelope[ShareCreated], status_code=201)
async def create_share(
    id: str, body: CreateShareRequest, request: Request, ctx: Ctx, db: Db
) -> Envelope[ShareCreated]:
    """Make a read-only link. The secret is in this answer only; it cannot be shown again."""
    wb = await get_owned(db, WorkbookRow, ctx.user.id, id)
    made = await share_service.create_link(db, wb, body.expires_in_days)
    await db.commit()
    return ok(request, made)


@router.get("/workbooks/{id}/shares", response_model=Envelope[list[ShareLink]])
async def list_shares(id: str, request: Request, ctx: Ctx, db: Db) -> Envelope[list[ShareLink]]:
    wb = await get_owned(db, WorkbookRow, ctx.user.id, id)
    return ok(request, await share_service.list_links(db, wb))


@router.delete("/workbooks/{id}/shares/{share_id}", response_model=Envelope[ShareLink | None])
async def revoke_share(
    id: str, share_id: str, request: Request, ctx: Ctx, db: Db
) -> Envelope[ShareLink | None]:
    """Stop a link working at once."""
    wb = await get_owned(db, WorkbookRow, ctx.user.id, id)
    await share_service.revoke_link(db, wb, share_id)
    await db.commit()
    return ok(request, None)
