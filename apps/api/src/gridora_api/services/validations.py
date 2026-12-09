"""Data validation (drop-down lists) of a sheet, as one undoable history entry (contract 0.15.0).

A cell has at most one rule, so making a list on a range first cuts that range out of the rules
that already cover it. Rules the app cannot edit (numbers between, custom formulas ...) are kept
untouched; a new list may not overlap them.
"""

from __future__ import annotations

import re
from typing import cast

from gridora_contracts.models import (
    CellsChangedResult,
    ErrorDetail,
    Operation,
    Range,
    SetValidationRequest,
    SheetMetaDelta,
    SheetRangeTarget,
    Validation,
)
from gridora_contracts.protocols import ValidationEngine
from sqlalchemy.ext.asyncio import AsyncSession

from ..composition.wiring import Services
from ..core.errors import DomainError
from ..db.models import WorkbookRow
from . import history as history_service
from .history import _engine_delta, _public_delta, commit_or_drop, entry_out, record_entry
from .working_copies import Entry, WorkingCopies

MAX_ITEMS = 200
MAX_LIST_CHARS = 255
_SOURCE = re.compile(r"^=?\$?[A-Za-z]{1,3}\$?\d{1,7}(:\$?[A-Za-z]{1,3}\$?\d{1,7})?$")


def _bad(code: str) -> DomainError:
    return DomainError("validation_failed", details=[ErrorDetail(code=code, message=code)])


def _conflict(code: str) -> DomainError:
    return DomainError("operation_conflict", details=[ErrorDetail(code=code, message=code)])


def _rect(r: Range) -> tuple[int, int, int, int]:
    return (r.r0, r.c0, r.r1, r.c1)


def _meets(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    return not (a[2] < b[0] or a[0] > b[2] or a[3] < b[1] or a[1] > b[3])


def _subtract(
    a: tuple[int, int, int, int], hole: tuple[int, int, int, int]
) -> list[tuple[int, int, int, int]]:
    """The parts of rectangle `a` that are not inside `hole` (at most four rectangles)."""
    if not _meets(a, hole):
        return [a]
    r0, c0, r1, c1 = a
    h0, k0, h1, k1 = hole
    out = []
    if r0 < h0:
        out.append((r0, c0, h0 - 1, c1))
    if r1 > h1:
        out.append((h1 + 1, c0, r1, c1))
    top, bottom = max(r0, h0), min(r1, h1)
    if c0 < k0:
        out.append((top, c0, bottom, k0 - 1))
    if c1 > k1:
        out.append((top, k1 + 1, bottom, c1))
    return out


def check_list(v: Validation) -> Validation:
    """A new rule from the app must be a plain list; refuse what Excel would not accept."""
    if v.kind != "list":
        raise _bad("validation.only_lists")
    if (v.items is None) == (v.source is None):
        raise _bad("validation.list_needs_items_or_source")
    if v.items is not None:
        items = [x.strip() for x in v.items]
        if not items or len(items) > MAX_ITEMS or any(not x or "," in x or '"' in x for x in items):
            raise _bad("validation.bad_items")
        if len(",".join(items)) > MAX_LIST_CHARS:
            raise _bad("validation.list_too_long")
        v = v.model_copy(update={"items": items})
    elif not _SOURCE.match(v.source or ""):
        raise _bad("validation.bad_source")
    return v.model_copy(update={"editable": True})


async def apply_validation(
    db: AsyncSession,
    services: Services,
    copies: WorkingCopies,
    row: WorkbookRow,
    entry: Entry,
    sheet_id: str,
    req: SetValidationRequest,
) -> CellsChangedResult:
    await history_service.check_capacity(db, row, req.base_seq)
    engine = cast(ValidationEngine, services.engine)
    eng_sheet = entry.to_engine(sheet_id)
    existing = await copies.call(entry, engine.get_validations, entry.handle, eng_sheet)
    hole = _rect(req.range)
    kept: list[Validation] = []
    for rule in existing:
        if not any(_meets(_rect(x), hole) for x in rule.ranges):
            kept.append(rule)
            continue
        if not rule.editable and req.validation is not None:
            raise _conflict("validation.overlaps_locked")
        pieces = [p for x in rule.ranges for p in _subtract(_rect(x), hole)]
        if pieces:
            kept.append(
                rule.model_copy(
                    update={
                        "ranges": [
                            Range(sheet_id=eng_sheet, r0=p[0], c0=p[1], r1=p[2], c1=p[3])
                            for p in pieces
                        ]
                    }
                )
            )
    after = list(kept)
    if req.validation is not None:
        new = check_list(req.validation).model_copy(
            update={
                "ranges": [
                    Range(sheet_id=eng_sheet, r0=hole[0], c0=hole[1], r1=hole[2], c1=hole[3])
                ]
            }
        )
        after.append(new)
    if after == existing:
        raise _conflict("validation.no_change")
    delta = await copies.call(entry, engine.set_validations, entry.handle, eng_sheet, after)
    public = _public_delta(delta, entry)
    public = cast(SheetMetaDelta, public)
    op = Operation(
        type="set_validation" if req.validation else "clear_validation",
        target=SheetRangeTarget(range=req.range.model_copy(update={"sheet_id": sheet_id})),
        params={"rules": len(after)},
    )
    h = await record_entry(
        db,
        copies,
        row,
        op,
        _with_public_ranges(public, sheet_id),
        "history.set_validation" if req.validation else "history.clear_validation",
    )
    await commit_or_drop(db, copies, row.id)
    return CellsChangedResult(history_entry=entry_out(h), sheet_id=sheet_id, cells=[], others=[])


def _with_public_ranges(delta: SheetMetaDelta, sheet_id: str) -> SheetMetaDelta:
    def fix(rules: list[Validation]) -> list[Validation]:
        return [
            v.model_copy(
                update={"ranges": [r.model_copy(update={"sheet_id": sheet_id}) for r in v.ranges]}
            )
            for v in rules
        ]

    return delta.model_copy(update={"before": fix(delta.before), "after": fix(delta.after)})


__all__ = ["apply_validation", "check_list", "_engine_delta"]
