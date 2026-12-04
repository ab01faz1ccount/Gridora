"""Suggestions (contract 0.9.0): which operations would help with this data. Nothing is applied."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from gridora_contracts.models import SuggestionRequest, SuggestionResult
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.envelope import Envelope, ok
from ...db.session import get_db
from ...services import suggestions as suggestion_service
from ...services.auth import AuthContext
from ..deps import auth

router = APIRouter(tags=["suggestions"])
Ctx = Annotated[AuthContext, Depends(auth)]
Db = Annotated[AsyncSession, Depends(get_db)]


@router.post("/documents/{id}/suggestions", response_model=Envelope[SuggestionResult])
async def suggest(
    id: str, body: SuggestionRequest, request: Request, ctx: Ctx, db: Db
) -> Envelope[SuggestionResult]:
    """Rule based and read only: accepting one opens the usual operation panel, with its preview."""
    return ok(
        request,
        await suggestion_service.suggest(db, request.app.state, ctx.user.id, id, body),
    )
