"""Rule based suggestions of operations for a source (contract 0.9.0). Read only."""

from __future__ import annotations

import uuid
from typing import Any

from gridora_contracts import Suggester
from gridora_contracts.models import SuggestionRequest, SuggestionResult, Target
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.errors import DomainError
from . import charts as chart_service


async def suggest(
    db: AsyncSession, st: Any, owner_id: uuid.UUID, doc_id: str, req: SuggestionRequest
) -> SuggestionResult:
    """The source must be the owner's and live in that document (same check as a chart source)."""
    doc = await chart_service._checked_source(db, owner_id, doc_id, req.source)
    executor = st.services.executor
    if not isinstance(executor, Suggester):
        raise DomainError("bad_request", "Suggestions need the real dataops package.")

    def run(src: Target, ctx: Any) -> SuggestionResult:
        return executor.suggest(req.model_copy(update={"source": src}), ctx)

    return await chart_service._with_source(db, st, owner_id, doc, req.source, run)
