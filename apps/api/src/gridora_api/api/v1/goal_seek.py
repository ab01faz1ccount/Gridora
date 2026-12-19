"""What-if analysis: Goal Seek."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.envelope import Envelope, ok
from ...db.session import get_db
from ...services import goal_seek as service
from ...services.auth import AuthContext
from ..deps import auth

router = APIRouter(tags=["what-if"])
Ctx = Annotated[AuthContext, Depends(auth)]
Db = Annotated[AsyncSession, Depends(get_db)]


@router.post("/workbooks/{id}/goal-seek", response_model=Envelope[service.GoalSeekResult])
async def goal_seek(
    id: str, body: service.GoalSeekRequest, request: Request, ctx: Ctx, db: Db
) -> Envelope[service.GoalSeekResult]:
    """Searches an input value that brings a formula cell to a goal. The sheet is left unchanged."""
    return ok(request, await service.seek(db, request.app.state, ctx.user.id, id, body))
