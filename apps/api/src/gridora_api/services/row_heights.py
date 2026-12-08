"""Custom row heights of a sheet, as one undoable history entry (contract 0.18.0)."""

from __future__ import annotations

from typing import cast

from gridora_contracts.models import (
    CellsChangedResult,
    Operation,
    Range,
    SetRowHeightsRequest,
    SheetMetaDelta,
    SheetRangeTarget,
)
from gridora_contracts.protocols import RowHeightEngine
from sqlalchemy.ext.asyncio import AsyncSession

from ..composition.wiring import Services
from ..db.models import WorkbookRow
from . import history as history_service
from .history import _public_delta, commit_or_drop, entry_out, record_entry
from .working_copies import Entry, WorkingCopies


async def apply_row_heights(
    db: AsyncSession,
    services: Services,
    copies: WorkingCopies,
    row: WorkbookRow,
    entry: Entry,
    sheet_id: str,
    req: SetRowHeightsRequest,
) -> CellsChangedResult:
    """Give rows a custom height (or the default again) as one history entry."""
    await history_service.check_capacity(db, row, req.base_seq)
    engine = cast(RowHeightEngine, services.engine)
    delta = await copies.call(
        entry,
        engine.set_row_heights,
        entry.handle,
        entry.to_engine(sheet_id),
        sorted(set(req.rows)),
        req.height,
    )
    public = cast(SheetMetaDelta, _public_delta(delta, entry))
    first, last = min(req.rows), max(req.rows)
    op = Operation(
        type="set_row_height" if req.height is not None else "reset_row_height",
        target=SheetRangeTarget(
            range=Range(sheet_id=sheet_id, r0=first, c0=0, r1=last, c1=0),
        ),
        params={"rows": len(set(req.rows)), "height": req.height},
    )
    h = await record_entry(
        db,
        copies,
        row,
        op,
        public,
        "history.set_row_height" if req.height is not None else "history.reset_row_height",
    )
    await commit_or_drop(db, copies, row.id)
    return CellsChangedResult(history_entry=entry_out(h), sheet_id=sheet_id, cells=[], others=[])
