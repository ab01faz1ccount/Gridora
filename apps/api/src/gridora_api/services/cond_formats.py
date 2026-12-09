"""Conditional formats (colour rules) of a sheet, as one undoable history entry (contract 0.16.0).

The app makes `cellIs`, `containsText`, `duplicateValues` and `uniqueValues` rules with a fill
colour, a font colour and bold. A new rule goes first (it wins a clash, as in Excel) and takes its
range over from the rules made here; rules the app cannot edit (colour scales, formulas ...) are
never touched. Each cell can carry any number of rules.
"""

from __future__ import annotations

import re
from typing import cast

from gridora_contracts.models import (
    CellsChangedResult,
    ConditionalFormat,
    ErrorDetail,
    Operation,
    Range,
    SetConditionalFormatRequest,
    SheetMetaDelta,
    SheetRangeTarget,
)
from gridora_contracts.protocols import ConditionalFormatEngine
from sqlalchemy.ext.asyncio import AsyncSession

from ..composition.wiring import Services
from ..core.errors import DomainError
from ..db.models import WorkbookRow
from . import history as history_service
from .history import _public_delta, commit_or_drop, entry_out, record_entry
from .validations import _conflict, _rect, _subtract
from .working_copies import Entry, WorkingCopies

MAX_RULES = 500
MAX_TEXT = 255
OPERATORS = (
    "greaterThan",
    "lessThan",
    "between",
    "equal",
    "notEqual",
    "greaterThanOrEqual",
    "lessThanOrEqual",
    "notBetween",
)
_COLOR = re.compile(r"^#[0-9A-Fa-f]{6}$")
_NUMBER = re.compile(r"^-?\d+(\.\d+)?([eE][+-]?\d+)?$")


def _bad(code: str) -> DomainError:
    return DomainError("validation_failed", details=[ErrorDetail(code=code, message=code)])


def _operand(text: str | None) -> str:
    """A number as typed, or a text quoted the way a formula quotes it."""
    t = (text or "").strip()
    if t == "":
        raise _bad("condformat.needs_value")
    if _NUMBER.match(t):
        return t
    if len(t) >= 2 and t[0] == t[-1] == '"':
        t = t[1:-1].replace('""', '"')
    if len(t) > MAX_TEXT:
        raise _bad("condformat.text_too_long")
    return '"' + t.replace('"', '""') + '"'


def check_rule(rule: ConditionalFormat) -> ConditionalFormat:
    """A new rule must be a simple kind with a look; refuse what Excel would not take."""
    if rule.kind == "other":
        raise _bad("condformat.only_simple")
    for c in (rule.fill_color, rule.font_color):
        if c is not None and not _COLOR.match(c):
            raise _bad("condformat.bad_color")
    fill = rule.fill_color.upper() if rule.fill_color else None
    font = rule.font_color.upper() if rule.font_color else None
    if fill is None and font is None and not rule.bold:
        raise _bad("condformat.needs_look")
    upd: dict[str, object] = {
        "fill_color": fill,
        "font_color": font,
        "dxf_id": None,
        "raw": None,
        "editable": True,
    }
    if rule.kind == "cellIs":
        if rule.operator not in OPERATORS:
            raise _bad("condformat.bad_operator")
        two = rule.operator in ("between", "notBetween")
        upd |= {
            "formula1": _operand(rule.formula1),
            "formula2": _operand(rule.formula2) if two else None,
            "text": None,
        }
    elif rule.kind == "containsText":
        text = (rule.text or "").strip()
        if text == "":
            raise _bad("condformat.needs_value")
        if len(text) > MAX_TEXT:
            raise _bad("condformat.text_too_long")
        upd |= {"text": text, "operator": "containsText", "formula1": None, "formula2": None}
    else:
        upd |= {"operator": None, "formula1": None, "formula2": None, "text": None}
    return rule.model_copy(update=upd)


async def apply_conditional_format(
    db: AsyncSession,
    services: Services,
    copies: WorkingCopies,
    row: WorkbookRow,
    entry: Entry,
    sheet_id: str,
    req: SetConditionalFormatRequest,
) -> CellsChangedResult:
    await history_service.check_capacity(db, row, req.base_seq)
    engine = cast(ConditionalFormatEngine, services.engine)
    eng_sheet = entry.to_engine(sheet_id)
    existing = await copies.call(entry, engine.get_conditional_formats, entry.handle, eng_sheet)
    hole = _rect(req.range)
    kept: list[ConditionalFormat] = []
    for rule in existing:
        if not rule.editable or not any(_meets(_rect(x), hole) for x in rule.ranges):
            kept.append(rule)
            continue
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
    if req.rule is not None:
        new = check_rule(req.rule).model_copy(
            update={
                "ranges": [
                    Range(sheet_id=eng_sheet, r0=hole[0], c0=hole[1], r1=hole[2], c1=hole[3])
                ]
            }
        )
        after.insert(0, new)
    if len(after) > MAX_RULES:
        raise _bad("condformat.too_many")
    if after == existing:
        raise _conflict("condformat.no_change")
    delta = await copies.call(entry, engine.set_conditional_formats, entry.handle, eng_sheet, after)
    public = _with_public_ranges(cast(SheetMetaDelta, _public_delta(delta, entry)), sheet_id)
    op = Operation(
        type="set_conditional_format" if req.rule else "clear_conditional_format",
        target=SheetRangeTarget(range=req.range.model_copy(update={"sheet_id": sheet_id})),
        params={"rules": len(after)},
    )
    h = await record_entry(
        db,
        copies,
        row,
        op,
        public,
        "history.set_conditional_format" if req.rule else "history.clear_conditional_format",
    )
    await commit_or_drop(db, copies, row.id)
    return CellsChangedResult(history_entry=entry_out(h), sheet_id=sheet_id, cells=[], others=[])


def _meets(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    return not (a[2] < b[0] or a[0] > b[2] or a[3] < b[1] or a[1] > b[3])


def _with_public_ranges(delta: SheetMetaDelta, sheet_id: str) -> SheetMetaDelta:
    def fix(rules: list[ConditionalFormat]) -> list[ConditionalFormat]:
        return [
            r.model_copy(
                update={"ranges": [x.model_copy(update={"sheet_id": sheet_id}) for x in r.ranges]}
            )
            for r in rules
        ]

    return delta.model_copy(
        update={"cf_before": fix(delta.cf_before), "cf_after": fix(delta.cf_after)}
    )
