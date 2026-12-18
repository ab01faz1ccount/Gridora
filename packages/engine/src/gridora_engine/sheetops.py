"""Sheet-level changes: add, rename, hide / show, move and delete a sheet (optional engine extension).

Same philosophy as `structure`: a narrow scope, and everything outside it is REFUSED with `operation_conflict`
and a plain reason instead of risking a file that Excel has to repair.

* rename   rewrites every formula that points at the sheet; refused when a defined name, a chart, a pivot table,
           an external link or a drop-down / colour rule inside another sheet points at it by name.
* hide     a view flag; at least one sheet must stay visible.
* move     changes the order; refused when the file has names that are bound to a sheet position.
* add      an empty sheet at the end (or at a position).
* copy     a new sheet with the cells (values, formulas, formats), merges, row heights, drop-down rules and the
           frozen / right-to-left view of another one. Colour rules, header filters, drawings, comments and
           Gridora charts are not copied. It is the same kind of sheet as an added one.
* delete   references to it become #REF! (their old text is kept so undo restores it); the sheet itself is kept in
           memory so undo brings back everything, widths and heights included.

A change is recorded as a `SheetStructureDelta` whose `change` has type "sheet_op". The same dict drives the first
application, a replay after the working copy was dropped, and (swapped) the undo.
"""
from __future__ import annotations

import re
import uuid
from typing import TYPE_CHECKING, Any

from gridora_contracts.models import Cell, Frozen, SheetStructureDelta
from gridora_contracts.protocols import WorkbookHandle

from .errors import GridoraEngineError, bad_request, too_large_for_history, validation_failed
from .formula.structure import drop_sheet_refs, refers_to, rename_sheet_refs
from .model.cellview import cell_to_internal
from .model.edits import apply_all
from .model.sheet import SheetStore
from .model.workbook import SheetState, WorkbookState

if TYPE_CHECKING:
    from .engine import GridoraEngine

_BAD_NAME = re.compile(r"[\\/?*\[\]:]")
_PART_PREFIXES = ("xl/charts/", "xl/pivotcache/", "xl/pivottables/", "xl/externallinks/")
OPS = ("rename", "visible", "move", "add", "delete", "copy")


def _refuse(reason: str, message: str) -> GridoraEngineError:
    return GridoraEngineError("operation_conflict", reason, message)


def _dump(cell: Cell) -> dict[str, Any]:
    return cell.model_dump(mode="json", exclude_none=True)


# -- checks --------------------------------------------------------------------------------------
def check_name(state: WorkbookState, name: str, own: SheetState | None = None) -> str:
    name = name.strip()
    if not name or len(name) > 31 or _BAD_NAME.search(name) or name.startswith("'") or name.endswith("'"):
        raise validation_failed("sheet.bad_name", "A sheet name has 1 to 31 characters and none of \\ / ? * [ ] :")
    if name.casefold() == "history":
        raise validation_failed("sheet.bad_name", "The name History is reserved by Excel.")
    for s in state.sheets:
        if s is not own and s.name.casefold() == name.casefold():
            raise validation_failed("sheet.name_taken", "Another sheet already has this name.")
    return name


def _names_region(state: WorkbookState) -> bytes:
    model = state.package
    if model is None:
        return b""
    raw = model.read(model.workbook_part)
    m = re.search(rb"<(?:\w+:)?definedNames\b.*?</(?:\w+:)?definedNames>", raw, re.DOTALL)
    return m.group() if m else b""


def _check_position_free(state: WorkbookState) -> None:
    """Names bound to a sheet by its position (localSheetId) would point at the wrong sheet."""
    model = state.package
    if model is not None and b"localSheetId" in model.read(model.workbook_part):
        raise _refuse("sheet.bound_names",
                      "This workbook has names that are tied to a sheet's position (print areas, filters, ...), "
                      "so sheets cannot be moved, added in the middle or deleted yet.")


def _check_only_worksheets(state: WorkbookState) -> None:
    model = state.package
    if model is None:
        return
    from .xlsx.workbookxml import parse_workbook

    info = parse_workbook(model.read(model.workbook_part), model.zin.limits, model.zin.deadline)
    if len(info.sheets) != len(state.sheets) - sum(1 for s in state.sheets if s.added):
        raise _refuse("sheet.chartsheets", "This workbook has chart sheets, so its sheet list cannot be changed yet.")


def _check_named_by_others(state: WorkbookState, sheet: SheetState) -> None:
    """Nothing outside the cells' formulas may point at this sheet by name."""
    model = state.package
    if model is None:
        return
    needle = sheet.name.casefold()
    escaped = xml_name(sheet.name).casefold()
    for part in model.by_name:
        if not part.lower().startswith(_PART_PREFIXES):
            continue
        # Only a chart / pivot table / link that actually names THIS sheet is in the way: a new or unused sheet is free.
        text = bytes(model.read(part)).decode("utf-8", "ignore").casefold()
        if needle in text or escaped in text:
            raise _refuse("sheet.charts_or_links",
                          "A chart, pivot table or external link in the file points at this sheet by name.")
    if needle in _names_region(state).decode("utf-8", "ignore").casefold():
        raise _refuse("sheet.defined_name", "A defined name refers to this sheet.")
    from .xlsx.exporter import _source_of

    for other in state.sheets:
        if other.added:
            continue
        src = _source_of(other)
        mm = src.mm
        if mm is None:
            continue
        around = (bytes(mm[: src.sheetdata_start]) + bytes(mm[src.close_end : src.size])).decode("utf-8", "ignore").casefold()
        if needle in around or xml_name(sheet.name).casefold() in around:
            raise _refuse("sheet.rule_refers",
                          "A drop-down list or colour rule in a sheet points at this sheet by name.")


def xml_name(name: str) -> str:
    return name.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _check_formulas(eng: GridoraEngine, state: WorkbookState, sheet: SheetState) -> None:
    for s in state.sheets:
        if s is sheet:
            continue
        if any(k >= 4 for k in s.fkind.values()) or s.arr1:
            for text in s.formulas.values():
                if refers_to(text, s.name, sheet.name):
                    raise _refuse("sheet.array_formulas", "An array formula points at this sheet.")
    if any(k >= 4 for k in sheet.fkind.values()) or sheet.array_ranges or sheet.arr1 or sheet.dyn:
        raise _refuse("sheet.array_formulas", "This sheet has array formulas or data tables.")


def _prepare(eng: GridoraEngine, state: WorkbookState) -> None:
    for s in state.sheets:
        if s.lazy is not None:
            s.lazy.materialize_all()
    if eng._has_formulas(state):
        eng._calc(state).ensure_built()


def _unshare(eng: GridoraEngine, state: WorkbookState, sheet: SheetState) -> None:
    from .model.shared import child_text

    if not any(s.fkind for s in state.sheets):
        return
    calc = eng._calc(state)
    for si, s in enumerate(state.sheets):
        groups = [k for k, kind in s.fkind.items() if kind in (2, 3)]
        if s is not sheet:
            groups = [k for k in groups if refers_to(
                (s.formulas.get(k) if s.fkind.get(k) == 2 else child_text(s, k)) or "", s.name, sheet.name)]
        if groups:
            calc.unshare(si, groups)


# -- formula rewriting ---------------------------------------------------------------------------
Rewrite = Any  # callable (text, own sheet name) -> new text


def _rewrite(state: WorkbookState, fn: Rewrite, skip: SheetState | None = None) -> list[tuple[str, int, int, str]]:
    """Apply `fn` to every formula of the workbook; returns [(sheet id, r, c, old text)] of the changed ones."""
    changed: list[tuple[str, int, int, str]] = []
    for s in state.sheets:
        if s is skip:
            continue
        edits = []
        for key, text in list(s.formulas.items()):
            new = fn(text, s.name)
            if new != text:
                r, c = key >> 14, key & 0x3FFF
                tag, val, style = s.store.get(r, c)
                edits.append((r, c, (tag, val, style, new)))
                changed.append((s.id, r, c, text))
        if edits:
            apply_all(s, edits)
    return changed


def _set_formulas(state: WorkbookState, items: list[tuple[str, int, int, str]]) -> None:
    per: dict[str, list[Any]] = {}
    for sid, r, c, text in items:
        s = state.sheet(sid)
        if s is None:
            continue
        tag, val, style = s.store.get(r, c)
        per.setdefault(sid, []).append((r, c, (tag, val, style, text)))
    for sid, edits in per.items():
        sheet = state.sheet(sid)
        assert sheet is not None
        apply_all(sheet, edits)


def _renumber(state: WorkbookState) -> None:
    for i, s in enumerate(state.sheets):
        s.index = i
    state.sheets_dirty = True
    state.calc = None  # formulas address sheets by position: the graph is rebuilt when next needed


def _recalculate(eng: GridoraEngine, state: WorkbookState) -> None:
    if eng._has_formulas(state):
        eng._calc(state).recalc(full=True)


# -- the operations ------------------------------------------------------------------------------
def apply_op(eng: GridoraEngine, wb: WorkbookHandle, change: dict[str, Any]) -> SheetStructureDelta:
    """The first application of a request; returns the delta that records it."""
    state = eng._state(wb)
    op = str(change.get("op", ""))
    if op not in OPS:
        raise bad_request("sheet.unknown_op", "This kind of sheet change is not supported.")
    try:
        if op == "add":
            return _do_add(eng, state, change)
        sheet = state.sheet(str(change["sheet_id"]))
        if op == "copy" and sheet is not None:
            return _do_copy(eng, state, sheet, change)
    except (KeyError, TypeError, ValueError):
        raise bad_request("sheet.bad_request", "The sheet change is not valid.") from None
    if sheet is None:
        raise GridoraEngineError("not_found", "sheet.unknown", "The sheet does not exist.")
    if op == "rename":
        return _do_rename(eng, state, sheet, str(change.get("name", "")))
    if op == "visible":
        return _do_visible(state, sheet, str(change.get("visible", "")))
    if op == "move":
        return _do_move(state, sheet, change.get("to"))
    return _do_delete(eng, state, sheet)


def _delta(sheet_id: str, **change: Any) -> SheetStructureDelta:
    return SheetStructureDelta(sheet_id=sheet_id, change={"type": "sheet_op", **change})


def _do_rename(eng: GridoraEngine, state: WorkbookState, sheet: SheetState, name: str) -> SheetStructureDelta:
    new = check_name(state, name, sheet)
    old = sheet.name
    if new == old:
        raise bad_request("sheet.same_name", "The sheet already has this name.")
    if new.casefold() != old.casefold():
        _prepare(eng, state)
        _check_named_by_others(state, sheet)
        _check_formulas(eng, state, sheet)
        _unshare(eng, state, sheet)
        _rewrite(state, lambda t, own: rename_sheet_refs(t, own, old, new))
    sheet.name = new
    state.sheets_dirty = True
    state.calc = None
    _recalculate(eng, state)
    return _delta(sheet.id, op="rename", old=old, new=new)


def _do_visible(state: WorkbookState, sheet: SheetState, visible: str) -> SheetStructureDelta:
    if visible not in ("visible", "hidden"):
        raise bad_request("sheet.bad_request", "A sheet is either shown or hidden.")
    before = sheet.visible
    if before == visible:
        raise bad_request("sheet.same_state", "The sheet is already in this state.")
    if visible == "hidden" and not any(s is not sheet and s.visible == "visible" for s in state.sheets):
        raise _refuse("sheet.last_visible", "At least one sheet must stay visible.")
    sheet.visible = visible  # type: ignore[assignment]
    state.sheets_dirty = True
    return _delta(sheet.id, op="visible", before=before, after=visible)


def _do_move(state: WorkbookState, sheet: SheetState, to: Any) -> SheetStructureDelta:
    try:
        target = int(to)
    except (TypeError, ValueError):
        raise bad_request("sheet.bad_request", "The new position is not valid.") from None
    if not 0 <= target < len(state.sheets):
        raise validation_failed("sheet.out_of_range", "The new position lies outside the sheet list.")
    here = state.sheets.index(sheet)
    if here == target:
        raise bad_request("sheet.same_state", "The sheet is already at this position.")
    _check_position_free(state)
    _check_only_worksheets(state)
    _move(state, sheet, target)
    return _delta(sheet.id, op="move", **{"from": here, "to": target})


def _move(state: WorkbookState, sheet: SheetState, target: int) -> None:
    state.sheets.remove(sheet)
    state.sheets.insert(target, sheet)
    _renumber(state)


def _do_add(eng: GridoraEngine, state: WorkbookState, change: dict[str, Any]) -> SheetStructureDelta:
    name = check_name(state, str(change.get("name", "")))
    if len(state.sheets) >= 255:
        raise validation_failed("sheet.too_many", "A workbook cannot have more than 255 sheets.")
    index = change.get("at")
    index = len(state.sheets) if index is None else int(index)
    if not 0 <= index <= len(state.sheets):
        raise validation_failed("sheet.out_of_range", "The new position lies outside the sheet list.")
    _check_only_worksheets(state)
    if index != len(state.sheets):
        _check_position_free(state)
    sid = str(change.get("sheet_id") or uuid.uuid4())
    _insert(state, SheetState(id=sid, name=name, index=index, store=SheetStore(state.budget), added=True), index)
    return _delta(sid, op="add", name=name, index=index)


def _copy_name(state: WorkbookState, base: str) -> str:
    """"Sheet1 (2)", "Sheet1 (3)" ...: the first free name that fits Excel's 31 characters."""
    n = 2
    while True:
        tail = f" ({n})"
        name = base[: 31 - len(tail)].rstrip() + tail
        if all(x.name.casefold() != name.casefold() for x in state.sheets):
            return name
        n += 1


def _do_copy(eng: GridoraEngine, state: WorkbookState, src: SheetState, change: dict[str, Any]) -> SheetStructureDelta:
    if len(state.sheets) >= 255:
        raise validation_failed("sheet.too_many", "A workbook cannot have more than 255 sheets.")
    raw = str(change.get("name") or "").strip()
    name = check_name(state, raw) if raw else _copy_name(state, src.name)
    at = change.get("at")
    index = state.sheets.index(src) + 1 if at is None else int(at)
    if not 0 <= index <= len(state.sheets):
        raise validation_failed("sheet.out_of_range", "The new position lies outside the sheet list.")
    _check_only_worksheets(state)
    if index != len(state.sheets):
        _check_position_free(state)
    _prepare(eng, state)
    if any(k >= 4 for k in src.fkind.values()) or src.array_ranges or src.arr1 or src.dyn:
        raise _refuse("sheet.array_formulas", "This sheet has array formulas or data tables, so it cannot be copied yet.")
    _unshare(eng, state, src)
    sid = str(uuid.uuid4())  # `sheet_id` of the request is the source
    _clone(eng, state, src, sid, name, index)
    return _delta(sid, op="copy", source=src.id, name=name, index=index)


def _clone(eng: GridoraEngine, state: WorkbookState, src: SheetState, sid: str, name: str, index: int) -> None:
    new = SheetState(id=sid, name=name, index=index, store=SheetStore(state.budget), added=True,
                     rtl=src.rtl, frozen=src.frozen)
    _insert(state, new, index)
    rows, cols = src.store.extent()
    changes: list[Any] = []
    for first, chunks in src.store.row_blocks(cols) if rows and cols else ():
        for c, ch in enumerate(chunks):
            if ch is None:
                continue
            for i in range(min(len(ch.tags), rows - first)):
                r = first + i
                text = src.formulas.get((r << 14) | c)
                if ch.tags[i] or ch.styles[i] or text is not None:
                    changes.append((r, c, (ch.tags[i], ch.vals[i], ch.styles[i], text)))
    apply_all(new, changes)
    new.dirty.clear()  # a made sheet is written whole; nothing here is "edited against a file"
    new.orig.clear()
    new.merges = list(src.merges)
    heights = eng._row_heights(src)
    new.row_heights = dict(heights)
    rules = eng._validations(src, src.id)
    new.validations = [v.model_copy(update={"ranges": [x.model_copy(update={"sheet_id": sid}) for x in v.ranges]}) for v in rules]
    state.calc = None
    _recalculate(eng, state)


def _insert(state: WorkbookState, sheet: SheetState, index: int) -> None:
    state.sheets.insert(index, sheet)
    _renumber(state)


def _remove(state: WorkbookState, sheet: SheetState) -> None:
    state.sheets.remove(sheet)
    _renumber(state)


def _do_delete(eng: GridoraEngine, state: WorkbookState, sheet: SheetState) -> SheetStructureDelta:
    if len(state.sheets) < 2:
        raise _refuse("sheet.last_sheet", "A workbook needs at least one sheet.")
    if sheet.visible == "visible" and not any(s is not sheet and s.visible == "visible" for s in state.sheets):
        raise _refuse("sheet.last_visible", "At least one sheet must stay visible.")
    _check_position_free(state)
    _check_only_worksheets(state)
    _prepare(eng, state)
    _check_named_by_others(state, sheet)
    _check_formulas(eng, state, sheet)
    if not sheet.added:
        _check_original_sheet(state, sheet)
    rows, cols = sheet.store.extent()
    from .structure import _removed_cells

    cells = _removed_cells(state, sheet, "row", 0, rows, rows, cols) if rows and cols else []
    if len(cells) > eng.limits.max_patch_cells:
        raise too_large_for_history()
    _unshare(eng, state, sheet)
    index = state.sheets.index(sheet)
    lost = _rewrite(state, lambda t, own: drop_sheet_refs(t, own, sheet.name), skip=sheet)
    state.graveyard[sheet.id] = sheet
    _remove(state, sheet)
    _recalculate(eng, state)
    return _delta(
        sheet.id, op="delete", name=sheet.name, index=index, visible=sheet.visible, rtl=sheet.rtl,
        frozen=sheet.frozen.model_dump() if sheet.frozen else None,
        cells=[_dump(c) for c in cells],
        lost=[{"sheet": sid, "r": r, "c": c, "text": text} for sid, r, c, text in lost],
    )


def _check_original_sheet(state: WorkbookState, sheet: SheetState) -> None:
    """A sheet that comes from a file must be a plain one: no relationships (drawings, comments, tables, ...)."""
    model = state.package
    if model is None:
        return
    from .package.parts import rels_name_for

    if model.has(rels_name_for(sheet.part_name)):
        raise _refuse("sheet.has_parts", "This sheet has drawings, comments, tables or links attached, so it cannot be deleted yet.")


# -- replay and undo -----------------------------------------------------------------------------
def apply_delta(eng: GridoraEngine, wb: WorkbookHandle, delta: SheetStructureDelta, inverse: bool) -> None:
    state = eng._state(wb)
    ch = delta.change
    op, sid = ch.get("op"), delta.sheet_id
    try:
        if op == "rename":
            _rename_to(eng, state, sid, str(ch["new" if inverse else "old"]), str(ch["old" if inverse else "new"]))
        elif op == "visible":
            _need(state, sid).visible = ch["before" if inverse else "after"]
            state.sheets_dirty = True
        elif op == "move":
            _move(state, _need(state, sid), int(ch["from" if inverse else "to"]))
        elif op == "add":
            if inverse:
                _remove(state, _need(state, sid))
            else:
                _insert(state, SheetState(id=sid, name=str(ch["name"]), index=int(ch["index"]),
                                          store=SheetStore(state.budget), added=True), int(ch["index"]))
        elif op == "copy":
            if inverse:
                _remove(state, _need(state, sid))
            else:
                _prepare(eng, state)
                src = _need(state, str(ch["source"]))
                _unshare(eng, state, src)
                _clone(eng, state, src, sid, str(ch["name"]), int(ch["index"]))
        elif op == "delete":
            _delete_again(eng, state, delta) if not inverse else _undelete(eng, state, delta)
        else:
            raise validation_failed("delta.unsupported_kind", "This kind of change is not supported yet.")
    except (KeyError, TypeError, ValueError):
        raise validation_failed("delta.out_of_range", "The change is not valid.") from None


def _need(state: WorkbookState, sid: str) -> SheetState:
    sheet = state.sheet(sid)
    if sheet is None:
        raise validation_failed("delta.out_of_range", "The change refers to a sheet that does not exist.")
    return sheet


def _rename_to(eng: GridoraEngine, state: WorkbookState, sid: str, current: str, target: str) -> None:
    sheet = _need(state, sid)
    _prepare(eng, state)
    _unshare(eng, state, sheet)
    if current.casefold() != target.casefold():
        _rewrite(state, lambda t, own: rename_sheet_refs(t, own, current, target))
    sheet.name = target
    state.sheets_dirty = True
    state.calc = None
    _recalculate(eng, state)


def _delete_again(eng: GridoraEngine, state: WorkbookState, delta: SheetStructureDelta) -> None:
    sheet = _need(state, delta.sheet_id)
    _prepare(eng, state)
    _unshare(eng, state, sheet)
    _rewrite(state, lambda t, own: drop_sheet_refs(t, own, sheet.name), skip=sheet)
    state.graveyard[sheet.id] = sheet
    _remove(state, sheet)
    _recalculate(eng, state)


def _undelete(eng: GridoraEngine, state: WorkbookState, delta: SheetStructureDelta) -> None:
    ch = delta.change
    index = int(ch["index"])
    sheet = state.graveyard.pop(delta.sheet_id, None)
    if sheet is None:  # the working copy was rebuilt: the sheet comes back from the recorded cells
        sheet = SheetState(
            id=delta.sheet_id, name=str(ch["name"]), index=index, store=SheetStore(state.budget), added=True,
            rtl=bool(ch.get("rtl")), visible=ch.get("visible", "visible"),
            frozen=Frozen.model_validate(ch["frozen"]) if ch.get("frozen") else None,
        )
        _insert(state, sheet, index)
        changes = []
        for raw in ch.get("cells", []):
            cell = Cell.model_validate(raw)
            tag, val, style, text = cell_to_internal(state, cell)
            changes.append((cell.r, cell.c, (tag, val, style, text)))
        apply_all(sheet, changes)
    else:
        _insert(state, sheet, index)
    _set_formulas(state, [(x["sheet"], int(x["r"]), int(x["c"]), str(x["text"])) for x in ch.get("lost", [])])
    state.calc = None
    _recalculate(eng, state)


__all__ = ["apply_delta", "apply_op", "check_name"]
