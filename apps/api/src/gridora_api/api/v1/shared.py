"""Share links, reader side: no sign-in, read only. The secret in the path is the credential.

Every answer says "no-store" and "no-referrer" so the secret is not kept by caches or sent to other
sites, and a link that is unknown, revoked or expired is a plain 404.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response
from gridora_contracts.models import CellWindow, SharedWorkbook, SheetMeta, Window
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.envelope import Envelope, ok
from ...core.errors import DomainError
from ...db.session import get_db
from ...services import shares as share_service
from ...services import workbooks as wb_service
from ..deps import client_ip

router = APIRouter(prefix="/shared", tags=["shared"])
Db = Annotated[AsyncSession, Depends(get_db)]


def _guard(request: Request, response: Response) -> None:
    request.app.state.public_limiter.check(client_ip(request))
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"


def _visible(sheets: list[SheetMeta]) -> list[SheetMeta]:
    """What a visitor without an account may see: never a hidden sheet."""
    return [s for s in sheets if s.visible == "visible"]


@router.get("/{token}", response_model=Envelope[SharedWorkbook])
async def shared_workbook(
    token: str, request: Request, response: Response, db: Db
) -> Envelope[SharedWorkbook]:
    _guard(request, response)
    row = await share_service.resolve(db, token)
    meta = wb_service.workbook_meta(row)
    return ok(request, SharedWorkbook(name=meta.name, sheets=_visible(meta.sheets)))


@router.get("/{token}/sheets/{sheet_id}/cells", response_model=Envelope[CellWindow])
async def shared_cells(
    token: str,
    sheet_id: str,
    request: Request,
    response: Response,
    db: Db,
    r0: Annotated[int, Query(ge=0)],
    c0: Annotated[int, Query(ge=0)],
    rows: Annotated[int, Query(ge=1)],
    cols: Annotated[int, Query(ge=1)],
) -> Envelope[CellWindow]:
    _guard(request, response)
    st = request.app.state
    cap_r, cap_c = st.settings.max_window_rows, st.settings.max_window_cols
    if rows > cap_r or cols > cap_c:
        raise DomainError(
            "validation_failed", f"The window is limited to {cap_r} rows x {cap_c} columns."
        )
    row = await share_service.resolve(db, token)
    if sheet_id not in {s.id for s in _visible(wb_service.workbook_meta(row).sheets)}:
        raise DomainError("not_found")
    entry = await wb_service.ensure_open(
        db,
        st.services,
        st.copies,
        st.layout,
        row,
        time_limit=st.settings.import_timeout_seconds,
        visitor=True,
    )
    window = Window(row0=r0, col0=c0, rows=rows, cols=cols)
    cw = await st.copies.call(
        entry, st.services.engine.get_cells, entry.handle, entry.to_engine(sheet_id), window
    )
    # Hidden rows (by a filter, or hidden in the uploaded file) stay hidden, and formulas are not
    # sent: they can name hidden sheets and cells. Values are what the visitor gets.
    cells = list(cw.cells)
    if st.services.filter_available:
        view = await st.copies.call(
            entry, st.services.engine.get_autofilter, entry.handle, entry.to_engine(sheet_id)
        )
        runs = view["hidden"]
        cells = [x for x in cells if not any(a <= x.r <= z for a, z in runs)]
    cells = [x.model_copy(update={"f": None}) for x in cells]
    return ok(request, cw.model_copy(update={"sheet_id": sheet_id, "cells": cells}))
