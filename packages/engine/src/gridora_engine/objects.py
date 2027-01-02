"""What goes with the cells when rows or columns are inserted or deleted: the model lists (merges,
rules, row heights, names) and the parts of the file that hold coordinates (see xlsx.refshift).

What the opposite shift would not bring back (something deleted with its line, a clipped range) is
kept in the delta, so that undo is exact.
"""
from __future__ import annotations

import base64
import zlib
from typing import Any

from gridora_contracts.models import Cell, ConditionalFormat, Range, StrValue, Validation
from gridora_contracts.protocols import WorkbookHandle

from .model.cellview import cell_to_internal
from .model.edits import apply_all
from .model.workbook import SheetState, WorkbookState
from .package.parts import PackageModel, resolve_target
from .xlsx import refshift
from .xlsx.refshift import Shift

_MAX_KEPT = 4 << 20  # compressed bytes of old parts one history entry may carry


def _opposite(shift: Shift) -> Shift:
    return Shift(shift.axis, "delete" if shift.op == "insert" else "insert", shift.at, shift.count, shift.target)


# -- model lists ----------------------------------------------------------------------------------------
def _range(shift: Shift, sheet_id: str, x: Range) -> Range | None:
    if x.sheet_id != sheet_id:
        return x
    lo, hi = ("r0", "r1") if shift.axis == "row" else ("c0", "c1")
    a, b = getattr(x, lo), getattr(x, hi)
    if shift.op == "insert":
        a, b = shift.clamp(a), shift.clamp(b)
    else:
        end = shift.at + shift.count
        if a >= shift.at and b < end:
            return None
        a = a if a < shift.at else max(a - shift.count, shift.at)
        b = b if b < shift.at else max(b - shift.count, shift.at - 1)
    return x.model_copy(update={lo: a, hi: b})


def _rules(shift: Shift, sheet: SheetState, own_moves: bool, target_id: str, rules: list[Any]) -> list[Any]:
    """Drop-down and colour rules: their ranges (on the moved sheet) and the references in their formulas."""
    out: list[Any] = []
    for rule in rules:
        change: dict[str, Any] = {}
        if own_moves:
            ranges = [y for y in (_range(shift, target_id, x) for x in rule.ranges) if y is not None]
            if not ranges:
                continue
            change["ranges"] = ranges
        for key in ("formula1", "formula2", "source"):
            text = getattr(rule, key, None)
            if text:
                change[key] = shift.formula(text, sheet.name)
        out.append(rule.model_copy(update=change))
    return out


def _merges(shift: Shift, merges: list[tuple[int, int, int, int]]) -> list[tuple[int, int, int, int]]:
    out = []
    for r0, c0, r1, c1 in merges:
        x = _range(shift, "s", Range(sheet_id="s", r0=r0, c0=c0, r1=r1, c1=c1))
        if x is not None and (x.r0, x.c0) != (x.r1, x.c1):
            out.append((x.r0, x.c0, x.r1, x.c1))
    return sorted(out)


def _heights(shift: Shift, heights: dict[int, float]) -> dict[int, float]:
    if shift.axis != "row":
        return dict(heights)
    return {n: h for r, h in heights.items() if (n := shift.index(r)) is not None}


# -- parts of the file ----------------------------------------------------------------------------------
def _part_changes(state: WorkbookState, sheet: SheetState, shift: Shift) -> tuple[dict[str, bytes], list[tuple[int, int, str]]]:
    """New bytes of every part that changes, and header cells that new table columns need."""
    model = state.package
    if not isinstance(model, PackageModel):
        return {}, []
    new: dict[str, bytes] = {}
    headers: list[tuple[int, int, str]] = []

    def put(name: str, data: bytes) -> None:
        if data != model.read(name):
            new[name] = data

    put(model.workbook_part, refshift.defined_names(model.read(model.workbook_part), shift))
    for name in list(model.by_name):
        low = name.lower()
        if not low.endswith(".xml") or "_rels/" in low:
            continue
        if low.startswith("xl/charts/"):
            put(name, refshift.chart(model.read(name), shift))
        elif low.startswith("xl/pivotcache/pivotcachedefinition"):
            put(name, refshift.pivot_cache(model.read(name), shift))
    if sheet.added or not sheet.part_name:
        return new, headers
    by_kind = {"comments": refshift.comments, "threadedComment": refshift.comments, "vmlDrawing": refshift.vml,
               "drawing": refshift.drawing, "pivotTable": refshift.pivot_table}
    for rel in model.relationships(sheet.part_name):
        if rel.external:
            continue
        kind = rel.type.rsplit("/", 1)[-1]
        if kind not in by_kind and kind != "table":
            continue
        actual = model.actual_name(resolve_target(sheet.part_name, rel.target))
        if actual is None:
            continue
        if kind == "table":
            got = refshift.table(model.read(actual), shift)
            if got.data is None:  # deleted as a whole: it keeps one empty cell rather than break the file
                continue
            put(actual, got.data)
            headers += got.new_headers
        else:
            put(actual, by_kind[kind](model.read(actual), shift))
    return new, headers


def _set_part(state: WorkbookState, name: str, data: bytes) -> None:
    model = state.package
    assert isinstance(model, PackageModel)
    part = model.by_name[name]
    part.data, part.state = data, "dirty"


# -- the move -------------------------------------------------------------------------------------------
def load_lists(eng: Any, wb: WorkbookHandle, state: WorkbookState) -> None:
    """Read every rule list and row height before anything moves (they are read from the file otherwise)."""
    for sheet in state.sheets:
        eng._validations(sheet, sheet.id)
        eng._cond_formats(wb, sheet, sheet.id)
        eng._row_heights(sheet)


def move(state: WorkbookState, sheet: SheetState, shift: Shift) -> dict[str, Any]:
    """Move everything that goes with the cells. Returns what only this record can bring back."""
    back = _opposite(shift)
    kept: dict[str, Any] = {}
    merged = _merges(shift, sheet.merges)
    if _merges(back, merged) != sorted(sheet.merges):
        kept["merges"] = [list(m) for m in sheet.merges]
    sheet.merges = merged

    lost_rules: dict[str, Any] = {}
    for other in state.sheets:
        own = other is sheet
        for attr, key in (("validations", "validations"), ("cond_formats", "cond_formats")):
            before = getattr(other, attr)
            if not before:
                continue
            after = _rules(shift, other, own, sheet.id, before)
            if _rules(back, other, own, sheet.id, after) != before:
                lost_rules.setdefault(str(other.index), {})[key] = [x.model_dump(mode="json") for x in before]
            setattr(other, attr, after)
    if lost_rules:
        kept["rules"] = lost_rules

    if sheet.row_heights is not None:
        moved = _heights(shift, sheet.row_heights)
        if _heights(back, moved) != sheet.row_heights:
            kept["row_heights"] = {str(r): h for r, h in sheet.row_heights.items()}
        sheet.row_heights = moved

    names = [d.ref for d in state.defined_names]
    for d in state.defined_names:
        d.ref = shift.formula(d.ref, "\0")
    if any(back.formula(d.ref, "\0") != old for d, old in zip(state.defined_names, names, strict=True)):
        kept["names"] = names

    new, headers = _part_changes(state, sheet, shift)
    old = {name: state.package.read(name) for name in new}
    for name, data in new.items():
        _set_part(state, name, data)
    packed = {name: base64.b64encode(zlib.compress(data)).decode() for name, data in old.items()}
    if packed and sum(map(len, packed.values())) <= _MAX_KEPT:
        kept["parts"] = packed
    if headers:
        changes = []
        for r, c, title in headers:
            tag, val, style, text = cell_to_internal(state, Cell(r=r, c=c, v=StrValue(k="str", s=title)))
            changes.append((r, c, (tag, val, style, text)))
        apply_all(sheet, changes)
    return kept


def restore(state: WorkbookState, sheet: SheetState, kept: dict[str, Any], rewrite: bool) -> None:
    """After the opposite shift: put back exactly what `move` kept. `rewrite`: the sheet XML went through both
    shifts (rather than being the untouched original again), so restored lists must be written from the model."""
    if "merges" in kept:
        sheet.merges = sorted((int(a), int(b), int(c), int(d)) for a, b, c, d in kept["merges"])
        sheet.merges_dirty = sheet.merges_dirty or rewrite
    for index, lists in kept.get("rules", {}).items():
        other = state.sheets[int(index)] if int(index) < len(state.sheets) else None
        if other is None:
            continue
        for key, model in (("validations", Validation), ("cond_formats", ConditionalFormat)):
            if key not in lists:
                continue
            rules = []
            for raw in lists[key]:
                rule = model.model_validate(raw)
                if other is sheet:  # sheet ids differ after the file was opened again
                    rule = rule.model_copy(update={"ranges": [x.model_copy(update={"sheet_id": sheet.id}) for x in rule.ranges]})
                rules.append(rule)
            setattr(other, key, rules)
            if rewrite:
                setattr(other, f"{key}_dirty", True)
    if "row_heights" in kept:
        sheet.row_heights = {int(r): float(h) for r, h in kept["row_heights"].items()}
        sheet.row_heights_dirty = sheet.row_heights_dirty or rewrite
    for d, ref in zip(state.defined_names, kept.get("names", []), strict=False):
        d.ref = ref
    model_ = state.package
    for name, packed in kept.get("parts", {}).items():
        if isinstance(model_, PackageModel) and name in model_.by_name:
            data = zlib.decompressobj().decompress(base64.b64decode(packed), 64 << 20)
            _set_part(state, name, data)
