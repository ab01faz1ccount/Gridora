"""WorkbookEngine implementation (contract v0.2.0). E0: skeleton only.

Handles are NOT thread-safe; apps/api serializes access per document.
"""
from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from gridora_contracts.models import (
    MAX_ROW_HEIGHT,
    MIN_ROW_HEIGHT,
    AuditResult,
    Cell,
    CellEdit,
    CellExplanation,
    CellPatchDelta,
    CellWindow,
    ColumnarRange,
    CompatibilityReport,
    ConditionalFormat,
    ConditionalLook,
    Delta,
    FileComment,
    FileExtras,
    NumValue,
    Range,
    SheetMetaDelta,
    SheetObjects,
    SheetPatch,
    StrValue,
    UnmergePlan,
    Validation,
    Window,
    Workbook,
)
from gridora_contracts.protocols import BlobStore, CsvOptions, WorkbookHandle

from .calc import Calculator
from .calc.calculator import resync_rect, split_fk
from .compat.report import build_report
from .csvio.importer import import_csv_file
from .csvio.writer import write_csv
from .errors import (
    GridoraEngineError,
    bad_request,
    too_large_for_history,
    validation_failed,
)
from .formatting import ensure_from_delta, table_of, to_out
from .formatting import format_cells as _format_cells
from .formatting import paste_formats as _paste_formats
from .formula.parser import FormulaSyntaxError
from .formula.parser import parse as parse_formula
from .limits import ResourceLimits
from .model.cellview import _own_date_style, cell_to_internal, internal_value, make_cell, read_cell
from .model.columnar import apply_range_snapshot, read_columnar, write_columnar
from .model.edits import Snap, apply_all, key_of, set_cell
from .model.values import ERR
from .model.workbook import SheetState, WorkbookState
from .xlsx.exporter import export_xlsx_file
from .xlsx.importer import import_xlsx_file

_ERR_NAME = 2  # index of #NAME? in model.values.ERR_CODES
_KNOWN_CONFIG = {"limits", "csv_neutralize_formulas", "csv_export_encoding", "calendar"}
_EXPORT_ENCODINGS = {"utf-8-sig", "utf-8", "windows-1256"}


_DATE_FN = re.compile(r"^\s*(TODAY|NOW|DATE|EDATE|EOMONTH|DATEVALUE|WORKDAY|WORKDAY\.INTL)\s*\(", re.IGNORECASE)


@dataclass
class Handle:
    """Opaque working-copy handle (satisfies contracts WorkbookHandle)."""

    id: str


class GridoraEngine:
    def __init__(self, config: Mapping[str, Any], blobs: BlobStore | None = None) -> None:
        self.blobs = blobs
        unknown = set(config) - _KNOWN_CONFIG
        if unknown:
            raise bad_request("config.unknown_key", "Unknown engine configuration key.")
        self.limits = ResourceLimits.from_mapping(config.get("limits", {}))
        self.csv_neutralize_formulas: bool = bool(config.get("csv_neutralize_formulas", True))
        enc = str(config.get("csv_export_encoding", "utf-8-sig"))
        if enc not in _EXPORT_ENCODINGS:
            raise bad_request("config.bad_encoding", "Unsupported CSV export encoding.")
        self.csv_export_encoding = enc
        cal = str(config.get("calendar", "jalali")).lower()
        if cal not in ("jalali", "gregorian", "hijri"):
            raise bad_request("config.bad_calendar", "calendar must be jalali, gregorian or hijri.")
        self.calendar = cal  # how formulas read/write (year, month, day); storage is always the Excel serial
        self._open: dict[str, WorkbookState] = {}
        self.now = None  # tests may set a callable returning a datetime for TODAY()/NOW()

    # -- registry ---------------------------------------------------------------------------
    def _new_handle(self, state: WorkbookState) -> Handle:
        h = Handle(id=state.id)
        self._open[h.id] = state
        return h

    def _state(self, wb: WorkbookHandle) -> WorkbookState:
        try:
            return self._open[wb.id]
        except KeyError:
            raise bad_request(
                "handle.unknown", "The workbook handle is unknown or already closed."
            ) from None

    def close(self, wb: WorkbookHandle) -> None:
        """Release the working copy. Closing an unknown or closed handle is a no-op."""
        state = self._open.pop(wb.id, None)
        if state is not None:
            state.close()

    # -- contract methods not implemented yet (DESIGN.md §15) -----------------------------------
    def import_xlsx(
        self, path: Path, *, file_id: str | None = None
    ) -> tuple[WorkbookHandle, Workbook, CompatibilityReport]:
        state = import_xlsx_file(path, self.limits, file_id)
        assert state.compat is not None
        handle = self._new_handle(state)
        if self._has_unsaved_results(state):
            # The file holds formulas but no results (openpyxl and similar save none): compute them now,
            # otherwise every such cell would be empty. Files that carry saved results are left as saved.
            self.recalculate(handle)
        return handle, state.to_model(), state.compat

    def import_csv(
        self, path: Path, options: CsvOptions, *, file_id: str | None = None
    ) -> tuple[WorkbookHandle, Workbook]:
        state = import_csv_file(path, options, self.limits, file_id)
        return self._new_handle(state), state.to_model()

    def get_cells(self, wb: WorkbookHandle, sheet_id: str, window: Window) -> CellWindow:
        state = self._state(wb)
        sheet = state.sheet(sheet_id)
        if sheet is None:
            raise GridoraEngineError("not_found", "sheet.unknown", "The sheet does not exist.")
        sheet.ensure(window.row0, window.row0 + window.rows)
        cells = [
            make_cell(state, sheet, r, c, tag, val, style)
            for r, c, tag, val, style in sheet.store.window(
                window.row0, window.col0, window.rows, window.cols
            )
        ]
        return CellWindow(
            sheet_id=sheet_id, row0=window.row0, col0=window.col0,
            rows=window.rows, cols=window.cols, cells=cells,
        )

    def find_cells(self, wb: WorkbookHandle, sheet_id: str, query: str, **opts: Any) -> tuple[list[tuple[int, int]], bool]:
        """v0.7.0 (optional extension): cells whose shown text contains `query`, row-major, after `after`."""
        from .find import find_cells

        return find_cells(self, wb, sheet_id, query, **opts)

    # ------------------------------------------------------------------------------ data validation (v0.15.0)
    def _validations(self, sheet: SheetState, sheet_id: str) -> list[Validation]:
        """The sheet's rules, read from the file's sheet tail the first time they are needed."""
        if sheet.validations is None:
            found: list[Validation] = []
            try:
                from .xlsx import dvxml
                from .xlsx.exporter import _source_of

                src = _source_of(sheet)
                tail = bytes(src.mm[src.close_end : src.size]) if src.mm is not None else b""
                found = dvxml.read(tail, sheet_id)
            except GridoraEngineError:
                found = []  # CSV, or a sheet whose layout cannot be patched: no rules known
            sheet.validations = found
        return list(sheet.validations)

    def get_validations(self, wb: WorkbookHandle, sheet_id: str) -> list[Validation]:
        return self._validations(self._merge_sheet(wb, sheet_id), sheet_id)

    def set_validations(self, wb: WorkbookHandle, sheet_id: str, after: list[Validation]) -> SheetMetaDelta:
        """Replace the sheet's rules; the delta (before = what was there) makes it undoable."""
        sheet = self._merge_sheet(wb, sheet_id)
        if sheet.restructured:
            raise GridoraEngineError("bad_request", "validation.after_structure", "Rows or columns were just inserted or deleted: save first.")
        before = self._validations(sheet, sheet_id)
        delta = SheetMetaDelta(sheet_id=sheet_id, before=before, after=list(after))
        self._apply_meta(sheet, delta.after)
        return delta

    @staticmethod
    def _apply_meta(sheet: SheetState, rules: list[Validation]) -> None:
        sheet.validations = list(rules)
        sheet.validations_dirty = True

    # ----------------------------------------------------------------------------- row heights (v0.18.0)
    def _row_heights(self, sheet: SheetState) -> dict[int, float]:
        if sheet.row_heights is None:
            src = getattr(sheet.lazy, "source", None)
            sheet.row_heights = dict(src.row_heights) if src is not None else {}
        return dict(sheet.row_heights)

    def get_row_heights(self, wb: WorkbookHandle, sheet_id: str) -> dict[int, float]:
        return self._row_heights(self._merge_sheet(wb, sheet_id))

    def set_row_heights(self, wb: WorkbookHandle, sheet_id: str, rows: list[int], height: float | None) -> SheetMetaDelta:
        """Give rows a custom height in points (None: the default again). The delta makes it undoable."""
        sheet = self._merge_sheet(wb, sheet_id)
        if sheet.restructured:
            raise GridoraEngineError("bad_request", "rowheight.after_structure", "Rows or columns were just inserted or deleted: save first.")
        if height is not None and not (MIN_ROW_HEIGHT <= height <= MAX_ROW_HEIGHT):
            raise GridoraEngineError("bad_request", "rowheight.out_of_range", "A row height must be between 4 and 409 points.")
        if not rows or any(r < 0 or r >= self.limits.max_rows for r in rows):
            raise GridoraEngineError("bad_request", "rowheight.bad_rows", "These rows are outside the sheet.")
        before = self._row_heights(sheet)
        after = dict(before)
        for r in set(rows):
            if height is None:
                after.pop(r, None)
            else:
                after[r] = height
        if after == before:
            raise GridoraEngineError("operation_conflict", "rowheight.no_change", "Those rows already have this height.")
        delta = SheetMetaDelta(sheet_id=sheet_id, what="row_heights", rh_before=before, rh_after=after)
        self._apply_rh(sheet, after)
        return delta

    @staticmethod
    def _apply_rh(sheet: SheetState, heights: dict[int, float]) -> None:
        sheet.row_heights = dict(heights)
        sheet.row_heights_dirty = True

    # ------------------------------------------------------------------------ conditional formats (v0.16.0)
    def _cond_formats(self, wb: WorkbookHandle, sheet: SheetState, sheet_id: str) -> list[ConditionalFormat]:
        """The sheet's rules, read from the file's sheet tail the first time they are needed."""
        if sheet.cond_formats is None:
            found: list[ConditionalFormat] = []
            try:
                from .xlsx import cfxml
                from .xlsx.exporter import _source_of

                src = _source_of(sheet)
                tail = bytes(src.mm[src.close_end : src.size]) if src.mm is not None else b""
                styles = self._state(wb).styles
                found = cfxml.read(tail, sheet_id, list(styles.dxfs) if styles is not None else [])
            except GridoraEngineError:
                found = []  # CSV, or a sheet whose layout cannot be patched: no rules known
            sheet.cond_formats = found
        return list(sheet.cond_formats)

    def get_conditional_formats(self, wb: WorkbookHandle, sheet_id: str) -> list[ConditionalFormat]:
        return self._cond_formats(wb, self._merge_sheet(wb, sheet_id), sheet_id)

    def set_conditional_formats(self, wb: WorkbookHandle, sheet_id: str, after: list[ConditionalFormat]) -> SheetMetaDelta:
        """Replace the sheet's rules; the delta (cf_before = what was there) makes it undoable."""
        sheet = self._merge_sheet(wb, sheet_id)
        if sheet.restructured:
            raise GridoraEngineError("bad_request", "condformat.after_structure", "Rows or columns were just inserted or deleted: save first.")
        before = self._cond_formats(wb, sheet, sheet_id)
        delta = SheetMetaDelta(sheet_id=sheet_id, what="conditional_formats", cf_before=before, cf_after=list(after))
        self._apply_cf(sheet, delta.cf_after)
        return delta

    @staticmethod
    def _apply_cf(sheet: SheetState, rules: list[ConditionalFormat]) -> None:
        sheet.cond_formats = list(rules)
        sheet.cond_formats_dirty = True

    def conditional_look(self, wb: WorkbookHandle, sheet_id: str, row0: int, col0: int, rows: int, cols: int) -> ConditionalLook:
        """The looks the rules give to the cells of a window (read only)."""
        from .cfeval import look_for_window

        sheet = self._merge_sheet(wb, sheet_id)
        rules = self._cond_formats(wb, sheet, sheet_id)
        return look_for_window(self, wb, sheet_id, rules, row0, col0, rows, cols)

    # ------------------------------------------------------------- comments and links of the file (v0.24.0)
    def get_file_extras(self, wb: WorkbookHandle) -> FileExtras:
        """The comments and external links the opened file carries (never changed; positions are the file's own)."""
        from .xlsx.extras import external_links, sheet_comments

        state = self._state(wb)
        if state.package is None:
            return FileExtras()
        found: list[FileComment] = []
        for sheet in state.sheets:
            if not sheet.part_name:
                continue
            for x in sheet_comments(state.package, sheet.part_name):
                found.append(FileComment(sheet_id=sheet.id, **x))
        return FileExtras(comments=found, external_links=external_links(state.package))

    # ---------------------------------------------------------------- charts and pivots in the file (v0.22.0)
    def get_sheet_objects(self, wb: WorkbookHandle, sheet_id: str) -> SheetObjects:
        """The charts and pivot tables the opened file has on a sheet, as the file draws them with the cell values now."""
        from .xlsx.drawings import sheet_objects

        state = self._state(wb)
        sheet = state.sheet(sheet_id)
        if sheet is None:
            raise GridoraEngineError("not_found", "sheet.unknown", "The sheet does not exist.")
        if state.package is None or not sheet.part_name:
            return SheetObjects(sheet_id=sheet_id)
        by_name = {s.name.casefold(): s for s in state.sheets}

        def read(name: str, r0: int, c0: int, r1: int, c1: int, display: bool = False) -> list[list[Any]] | None:
            target = by_name.get(name.casefold())
            if target is None:
                return None
            got = self.get_cells(wb, target.id, Window(row0=r0, col0=c0, rows=r1 - r0 + 1, cols=c1 - c0 + 1))
            grid: list[list[Any]] = [[None] * (c1 - c0 + 1) for _ in range(r1 - r0 + 1)]
            for cell in got.cells:
                if r0 <= cell.r <= r1 and c0 <= cell.c <= c1:
                    v = cell.v
                    if isinstance(v, NumValue):
                        grid[cell.r - r0][cell.c - c0] = cell.d if display and cell.d else v.n
                    elif isinstance(v, StrValue):
                        grid[cell.r - r0][cell.c - c0] = v.s
            return grid

        def id_for(name: str) -> str | None:
            target = by_name.get(name.casefold())
            return target.id if target is not None else None

        found = sheet_objects(state.package, sheet.part_name, sheet_id, read, id_for)
        return SheetObjects.model_validate(found)

    # ------------------------------------------------------------------------------------ merged cells (v0.11.0)
    def get_merges(self, wb: WorkbookHandle, sheet_id: str) -> list[Range]:
        sheet = self._merge_sheet(wb, sheet_id)
        return [Range(sheet_id=sheet_id, r0=a, c0=b, r1=c, c1=d) for a, b, c, d in sorted(sheet.merges)]

    def unmerge_plan(self, wb: WorkbookHandle, sheet_id: str, ranges: list[Range] | None, fill: bool) -> UnmergePlan:
        """The merges concerned and the edits that copy each top-left value into the cells it covered. Nothing changes."""
        from .merges import plan_unmerge

        sheet = self._merge_sheet(wb, sheet_id)
        return plan_unmerge(self, wb, sheet, sheet_id, ranges, fill)

    def unmerge(self, wb: WorkbookHandle, sheet_id: str, ranges: list[Range] | None, fill: bool) -> Delta:
        """Remove merges (optionally copying each top-left value into the cells it covered) as one undoable delta."""
        sheet = self._merge_sheet(wb, sheet_id)
        if sheet.restructured:
            raise GridoraEngineError("bad_request", "merge.after_structure", "Rows or columns were just inserted or deleted: save first.")
        plan = self.unmerge_plan(wb, sheet_id, ranges, fill)
        if plan.edits:
            delta = self.apply_cell_edits(wb, sheet_id, plan.edits)
        else:
            delta = CellPatchDelta(sheet_id=sheet_id, before=[], after=[])
        gone = [(m.r0, m.c0, m.r1, m.c1) for m in plan.merges]
        self._set_merges(sheet, gone, remove=True)
        assert isinstance(delta, CellPatchDelta)
        return delta.model_copy(update={"merges_removed": gone})

    def merge_cells(self, wb: WorkbookHandle, sheet_id: str, rng: Range, clear: bool) -> Delta:
        """Merge `rng` into one cell: only the top-left value stays. One undoable delta (`merges_added`)."""
        from .merges import plan_merge

        sheet = self._merge_sheet(wb, sheet_id)
        if sheet.restructured:
            raise GridoraEngineError("bad_request", "merge.after_structure", "Rows or columns were just inserted or deleted: save first.")
        edits = plan_merge(self, wb, sheet, sheet_id, rng, clear)
        if edits:
            delta = self.apply_cell_edits(wb, sheet_id, edits)
        else:
            delta = CellPatchDelta(sheet_id=sheet_id, before=[], after=[])
        added = [(rng.r0, rng.c0, rng.r1, rng.c1)]
        self._set_merges(sheet, added, remove=False)
        assert isinstance(delta, CellPatchDelta)
        return delta.model_copy(update={"merges_added": added})

    @staticmethod
    def _set_merges(sheet: SheetState, merges: list[tuple[int, int, int, int]], *, remove: bool) -> None:
        wanted = {(m[0], m[1], m[2], m[3]) for m in merges}
        if remove:
            sheet.merges = [m for m in sheet.merges if m not in wanted]
        else:
            have = set(sheet.merges)
            sheet.merges = sorted(have | wanted)
        sheet.merges_dirty = True

    def _merge_sheet(self, wb: WorkbookHandle, sheet_id: str) -> SheetState:
        sheet = self._state(wb).sheet(sheet_id)
        if sheet is None:
            raise GridoraEngineError("not_found", "sheet.unknown", "The sheet does not exist.")
        return sheet

    def audit_sheet(self, wb: WorkbookHandle, sheet_id: str) -> AuditResult:
        """v0.14.0 (optional extension, FormulaAuditor): silent mistakes in the formulas of a sheet."""
        from .audit import audit_sheet

        self._merge_sheet(wb, sheet_id)
        return audit_sheet(self, wb, sheet_id)

    def explain_cell(self, wb: WorkbookHandle, sheet_id: str, r: int, c: int) -> CellExplanation:
        """v0.10.0 (optional extension, FormulaExplainer): what a cell holds and, for an error, the likely reasons."""
        from .explain import explain_cell

        if self._state(wb).sheet(sheet_id) is None:
            raise GridoraEngineError("not_found", "sheet.unknown", "The sheet does not exist.")
        return explain_cell(self, wb, sheet_id, r, c)

    def fill_edits(self, wb: WorkbookHandle, sheet_id: str, source: tuple[int, int, int, int],
                   target: tuple[int, int, int, int]) -> list[CellEdit]:
        """v0.7.0 (optional extension): the edits that continue `source` into the adjacent `target`."""
        from .fill import fill_edits

        try:
            return fill_edits(self, wb, sheet_id, source, target)
        except ValueError as e:
            code = str(e)
            raise bad_request(code, "The fill range does not fit the selection." if code == "fill.shape"
                              else "The fill range is too large.") from None

    def apply_structure_change(self, wb: WorkbookHandle, change: dict[str, Any]) -> Delta:
        """Optional extension (StructureEngine): insert or delete rows/columns of one sheet.

        change = {"type": "axis_shift", "sheet_id", "axis": "row"|"col", "op": "insert"|"delete",
                  "at": 0-based index, "count": >= 1}. Returns a SheetStructureDelta."""
        from .structure import apply_change

        return apply_change(self, wb, change)

    # -- FormattingEngine (contract 0.8.0) ----------------------------------------------------
    def get_styles(self, wb: WorkbookHandle, ids: list[int]) -> list[Any]:
        table = table_of(self._state(wb))
        return [to_out(table, i if 0 <= i < len(table.xf_numfmt) else 0) for i in ids]

    def get_sheet_layout(self, wb: WorkbookHandle, sheet_id: str) -> Any:
        from gridora_contracts.models import SheetLayout

        self._sheet(wb, sheet_id)
        return SheetLayout(sheet_id=sheet_id)  # column widths and row heights are not read yet

    def format_cells(self, wb: WorkbookHandle, rng: Range, change: dict[str, Any]) -> Delta:
        return _format_cells(self, wb, rng, change)

    def paste_formats(self, wb: WorkbookHandle, src: Range, dst: Range) -> Delta:
        """v0.28.0 (extension): the look of `src` onto `dst`, cell by cell."""
        return _paste_formats(self, wb, src, dst)

    def apply_cell_edits(self, wb: WorkbookHandle, sheet_id: str, edits: list[CellEdit]) -> Delta:
        state, sheet = self._sheet(wb, sheet_id)
        limits = self.limits
        if len(edits) > limits.max_patch_cells:
            raise too_large_for_history()
        final: dict[int, CellEdit] = {}
        ftext: dict[int, str] = {}
        for e in edits:  # validate everything first; the last edit of a cell wins
            if e.r >= limits.max_rows or e.c >= limits.max_cols:
                raise validation_failed("edit.out_of_range", "A cell lies outside the sheet limits.")
            if e.formula is not None and e.value is not None:
                raise validation_failed("edit.value_and_formula", "A cell edit has either a value or a formula, not both.")
            if e.formula is not None:
                text = e.formula.removeprefix("=")
                if not text.strip() or len(text) > limits.max_field_chars:
                    raise validation_failed("edit.formula_syntax", "The formula is empty or too long.")
                try:
                    parse_formula(text)
                except FormulaSyntaxError:
                    raise validation_failed("edit.formula_syntax", "The formula is not valid.") from None
                ftext[key_of(e.r, e.c)] = text
            v = e.value
            if v is not None and v.k == "num" and (v.n != v.n or v.n in (float("inf"), float("-inf"))):
                raise validation_failed("edit.invalid_number", "The number is not a finite value.")
            if v is not None and v.k == "str" and len(v.s) > limits.max_field_chars:
                raise validation_failed("edit.string_too_long", "The text is longer than 32,767 characters.")
            k = key_of(e.r, e.c)
            final[k] = e
            if e.formula is None:
                ftext.pop(k, None)
        self._load_for_edit(sheet, [(k >> 14) for k in final])
        dissolved, arrays_gone = self._dissolve_arrays(sheet, final)
        for k in final:
            if self._protected(sheet, k >> 14, k & 0x3FFF):
                raise validation_failed(
                    "edit.protected_formula_cell",
                    "This cell belongs to an array formula or data table and cannot be edited yet.",
                )
        calc = self._calc(state) if (ftext or dissolved or self._has_formulas(state)) else None
        if calc is not None:
            calc.ensure_built()
            for fk in dissolved:
                calc.array_rect.pop(fk, None)
            calc.unshare(sheet.index, list(final))
        before: dict[tuple[int, int, int], Cell] = {}
        changes: list[tuple[int, int, Snap]] = []
        for k, e in final.items():
            r, c = k >> 14, k & 0x3FFF
            before[(sheet.index, r, c)] = read_cell(state, sheet, r, c)
            _tag, _val, style = sheet.store.get(r, c)
            tag, val, style = internal_value(state, e.value, style, make_date_style=True)
            ft = ftext.get(k)
            if ft is not None and _DATE_FN.match(ft):  # like Excel: a formula that gives a date shows as one
                tbl = state.styles
                if tbl is None or not (0 < style < len(tbl.xf_is_date) and tbl.xf_is_date[style]):
                    made_style = _own_date_style(state, style)
                    if made_style is not None:
                        style = made_style
            changes.append((r, c, (tag, val, style, ft)))
        apply_all(sheet, changes)
        extra: list[tuple[int, int, int, Snap]] = []
        if calc is not None:
            for k in final:
                calc.set_formula(sheet.index, k, ftext.get(k))
            seeds = [(sheet.index, k >> 14, k & 0x3FFF) for k in final]
            fks = [(sheet.index << 40) | k for k in ftext]
            for fk in fks:  # an unknown function evaluates to #NAME? like Excel (it stays frozen afterwards)
                if fk in calc.frozen:
                    _s, r_, c_ = split_fk(fk)
                    _t, _v, st = sheet.store.get(r_, c_)
                    set_cell(sheet, r_, c_, (ERR, float(_ERR_NAME), st, sheet.formulas.get(fk & ((1 << 40) - 1))))
            extra = calc.recalc(seeds, fks)
        patch = self._build_patch(state, sheet, before, extra)
        table = state.styles
        if table is not None:  # formats this edit made (a date format for a typed date) travel with it, for undo/redo
            made = sorted({c.s for c in patch.after if c.s and c.s >= table.n_imported})
            if made:
                patch = patch.model_copy(update={"styles": [to_out(table, i) for i in made]})
        if arrays_gone:
            patch = patch.model_copy(update={"arrays_removed": arrays_gone})
        return patch

    def _build_patch(
        self, state: WorkbookState, sheet: SheetState, before: dict[tuple[int, int, int], Cell],
        extra: list[tuple[int, int, int, Snap]],
    ) -> CellPatchDelta:
        for s_, r_, c_, snap in extra:
            if (s_, r_, c_) not in before:
                tag, val, style, _text = snap
                other = state.sheets[s_]
                before[(s_, r_, c_)] = make_cell(state, other, r_, c_, tag, val, style)
        per: dict[int, tuple[list[Cell], list[Cell]]] = {}
        for (s_, r_, c_), b in before.items():
            bl, al = per.setdefault(s_, ([], []))
            bl.append(b)
            al.append(read_cell(state, state.sheets[s_], r_, c_))
        own_b, own_a = per.pop(sheet.index, ([], []))
        others = [
            SheetPatch(sheet_id=state.sheets[s_].id, before=bl, after=al) for s_, (bl, al) in sorted(per.items())
        ]
        return CellPatchDelta(sheet_id=sheet.id, before=own_b, after=own_a, others=others)

    def apply_delta(self, wb: WorkbookHandle, delta: Delta, *, inverse: bool) -> None:
        if delta.kind == "range_snapshot":
            state, sheet = self._sheet(wb, delta.sheet_id)
            self._before_bulk(state)
            apply_range_snapshot(state, sheet, delta, inverse, self.limits, self.blobs)
            rg = delta.range
            self._after_bulk(state, sheet, rg.r0, rg.c0, rg.r1, rg.c1)
            return
        if delta.kind == "sheet_structure":
            from .structure import apply_structure

            apply_structure(self, wb, delta, inverse)
            return
        if delta.kind == "sheet_meta":
            sheet = self._merge_sheet(wb, delta.sheet_id)
            if delta.what == "row_heights":
                self._row_heights(sheet)
                self._apply_rh(sheet, delta.rh_before if inverse else delta.rh_after)
                return
            if delta.what == "conditional_formats":
                self._cond_formats(wb, sheet, delta.sheet_id)
                self._apply_cf(sheet, delta.cf_before if inverse else delta.cf_after)
                return
            self._validations(sheet, delta.sheet_id)  # make sure the file's own rules were read before they are replaced
            self._apply_meta(sheet, delta.before if inverse else delta.after)
            return
        if delta.kind != "cell_patch":
            raise validation_failed("delta.unsupported_kind", "This kind of change is not supported yet.")
        state, sheet = self._sheet(wb, delta.sheet_id)
        if delta.styles:
            ensure_from_delta(state, delta.styles)
        cells = delta.before if inverse else delta.after
        if len(cells) > self.limits.max_patch_cells:
            raise too_large_for_history()
        for cell in cells:
            if cell.r >= self.limits.max_rows or cell.c >= self.limits.max_cols or (cell.s or 0) > 65535:
                raise validation_failed("delta.out_of_range", "The change refers to a cell outside the sheet.")
        self._load_for_edit(sheet, [cell.r for cell in cells])
        changes: list[tuple[int, int, Snap]] = []
        for cell in cells:
            tag, val, style, text = cell_to_internal(state, cell)
            changes.append((cell.r, cell.c, (tag, val, style, text)))
        apply_all(sheet, changes)
        for r0, c0, r1, c1 in delta.arrays_removed:  # undo makes the array again, redo replaces it again
            anchor = (r0 << 14) | c0
            if inverse:
                if (r0, c0, r1, c1) not in sheet.array_ranges:
                    sheet.array_ranges.append((r0, c0, r1, c1))
                sheet.fkind[anchor] = 4
            else:
                if (r0, c0, r1, c1) in sheet.array_ranges:
                    sheet.array_ranges.remove((r0, c0, r1, c1))
                sheet.fkind.pop(anchor, None)
        self._sync_calc(state, sheet, [(c.r, c.c) for c in cells])
        calc = state.calc
        if inverse and delta.arrays_removed and calc is not None and calc.built:
            for r0, c0, r1, c1 in delta.arrays_removed:
                fk = (sheet.index << 40) | (r0 << 14) | c0
                if fk in calc.asts:
                    calc.candidates.discard(fk)
                    calc.spill_rects.pop(fk, None)
                    calc.dyn.discard(fk)
                    sheet.dyn.discard((r0 << 14) | c0)
                    calc.array_rect[fk] = (r0, c0, r1, c1)
        if delta.merges_removed:
            self._set_merges(sheet, list(delta.merges_removed), remove=not inverse)
        if delta.merges_added:
            self._set_merges(sheet, list(delta.merges_added), remove=inverse)
        for other in delta.others:
            osheet = state.sheet(other.sheet_id)
            if osheet is None:
                raise validation_failed("delta.out_of_range", "The change refers to a sheet that does not exist.")
            ocells = other.before if inverse else other.after
            self._load_for_edit(osheet, [c.r for c in ocells])
            ochanges = []
            for cell in ocells:
                tag, val, style, text = cell_to_internal(state, cell)
                ochanges.append((cell.r, cell.c, (tag, val, style, text)))
            apply_all(osheet, ochanges)
            self._sync_calc(state, osheet, [(c.r, c.c) for c in ocells])

    # -- ColumnarEngine (contract 0.4.1) ------------------------------------------------------
    def read_range_columnar(self, wb: WorkbookHandle, rng: Range) -> ColumnarRange:
        state, sheet = self._sheet(wb, rng.sheet_id)
        return read_columnar(state, sheet, rng, self.limits)

    def write_range_columnar(self, wb: WorkbookHandle, rng: Range, data: ColumnarRange) -> Delta:
        state, sheet = self._sheet(wb, rng.sheet_id)
        self._before_bulk(state)
        if state.calc is not None and state.calc.built:
            shared = [k for k, kind in sheet.fkind.items()
                      if kind in (2, 3) and rng.r0 <= (k >> 14) <= rng.r1 and rng.c0 <= (k & 0x3FFF) <= rng.c1]
            if shared:
                state.calc.unshare(sheet.index, shared)
        delta = write_columnar(state, sheet, rng, data, self.limits, self.blobs)
        self._after_bulk(state, sheet, rng.r0, rng.c0, rng.r1, rng.c1)
        return delta

    # -- helpers ----------------------------------------------------------------------------
    def _sheet(self, wb: WorkbookHandle, sheet_id: str) -> tuple[WorkbookState, SheetState]:
        state = self._state(wb)
        sheet = state.sheet(sheet_id)
        if sheet is None:
            raise GridoraEngineError("not_found", "sheet.unknown", "The sheet does not exist.")
        return state, sheet

    @staticmethod
    def _load_for_edit(sheet: SheetState, rows: list[int]) -> None:
        """Make sure every row about to change is materialized BEFORE it changes (a later lazy
        parse would overwrite edits). Sheets with shared/array formulas are loaded completely so
        the protection check sees every formula group."""
        lazy = sheet.lazy
        if lazy is None:
            return
        src = getattr(lazy, "source", None)
        if src is not None and (src.array_count or src.shared_count):
            lazy.materialize_all()
            return
        for block in sorted({r >> 8 for r in rows}):
            lazy.ensure(block << 8, (block << 8) + 1)

    @staticmethod
    def _dissolve_arrays(
        sheet: SheetState, final: dict[int, CellEdit]
    ) -> tuple[list[int], list[tuple[int, int, int, int]]]:
        """Editing the first cell of an imported (Ctrl+Shift+Enter) array formula replaces the whole
        array: its other cells are emptied (a new formula there spills again by itself, like Excel 365).
        Changing only another cell of the array stays refused. Returns the formula keys and the ranges."""
        out: list[int] = []
        gone: list[tuple[int, int, int, int]] = []
        for r0, c0, r1, c1 in list(sheet.array_ranges):
            anchor = (r0 << 14) | c0
            hit = [k for k in final if r0 <= (k >> 14) <= r1 and c0 <= (k & 0x3FFF) <= c1]
            if not hit or anchor not in final:
                continue
            sheet.array_ranges.remove((r0, c0, r1, c1))
            sheet.fkind.pop(anchor, None)
            for r in range(r0, r1 + 1):
                for c in range(c0, c1 + 1):
                    k = (r << 14) | c
                    if k != anchor and k not in final:
                        final[k] = CellEdit(r=r, c=c)  # emptied
            out.append((sheet.index << 40) | anchor)
            gone.append((r0, c0, r1, c1))
        return out, gone

    @staticmethod
    def _protected(sheet: SheetState, r: int, c: int) -> bool:
        if sheet.fkind.get((r << 14) | c, 0) >= 4:  # array formula / data table (shared groups are un-shared)
            return True
        return any(r0 <= r <= r1 and c0 <= c <= c1 for r0, c0, r1, c1 in sheet.array_ranges)

    def recalculate(self, wb: WorkbookHandle) -> None:
        state = self._state(wb)
        if not self._has_formulas(state):
            return
        self._calc(state).recalc(full=True)

    def detect_date_columns(self, wb: WorkbookHandle, sheet_id: str) -> list[dict[str, Any]]:
        """Columns that hold dates (real dates or date-looking text). Not part of the contract yet."""
        from .model.datecols import detect_date_columns

        state, sheet = self._sheet(wb, sheet_id)
        return [{"col": d.col, "kind": d.kind, "calendar": d.calendar, "header_row": d.header_row,
                 "dates": d.dates, "total": d.total} for d in detect_date_columns(state, sheet)]

    def set_calendar(self, wb: WorkbookHandle, calendar: str) -> None:
        """Switch the calendar date functions use for this workbook and recalculate (not part of the contract yet)."""
        cal = str(calendar).lower()
        if cal not in ("jalali", "gregorian", "hijri"):
            raise bad_request("config.bad_calendar", "calendar must be jalali, gregorian or hijri.")
        state = self._state(wb)
        self._calc(state).env.calendar = cal
        state.calc.calendar = cal
        self.recalculate(wb)

    # -- header filter (a view: not part of the edit history; not part of the contract yet) --------
    def get_autofilter(self, wb: WorkbookHandle, sheet_id: str) -> dict[str, Any]:
        """{"filter": spec or None, "hidden": [[first, last], ...]} - the sheet's header filter and every hidden row."""
        state, sheet = self._sheet(wb, sheet_id)
        return self._filter_view(state, sheet)

    def set_autofilter(self, wb: WorkbookHandle, sheet_id: str, spec: dict[str, Any] | None) -> dict[str, Any]:
        """Replace the sheet's header filter (None removes it) and hide the rows its criteria reject. Not an edit:
        cells never change. Returns what get_autofilter returns."""
        from .model import autofilter as af_mod

        state, sheet = self._sheet(wb, sheet_id)
        old = sheet.autofilter
        src = getattr(sheet.lazy, "source", None)
        file_hidden: set[int] = set(src.hidden_rows) if src is not None else set()
        if spec is None:
            if old is not None:
                sheet.filter_released |= {r for r in file_hidden if old.r0 < r <= old.r1}
                sheet.autofilter, sheet.filter_hidden = None, None
                self._filter_changed(wb, state, sheet)
            return self._filter_view(state, sheet)
        af = af_mod.from_spec(spec, self.limits.max_rows, self.limits.max_cols)
        if src is not None and src.features.children.get("tableParts"):
            raise GridoraEngineError("operation_conflict", "filter.sheet_has_table",
                                     "This sheet has an Excel table, which has its own filter arrows.")
        if old is not None and old.locked:
            raise GridoraEngineError("operation_conflict", "filter.locked",
                                     "This filter uses conditions that can only be changed in Excel. Remove it first.")
        if af.criteria:  # applying criteria decides every row of the range, including rows hidden by hand in the file
            sheet.filter_released |= {r for r in file_hidden if af.r0 < r <= af.r1}
        sheet.autofilter = af
        sheet.filter_hidden = af_mod.compute_hidden(state, sheet, af)
        self._filter_changed(wb, state, sheet)
        return self._filter_view(state, sheet)

    def filter_values(
        self, wb: WorkbookHandle, sheet_id: str, col: int, search: str = "", limit: int = 500
    ) -> dict[str, Any]:
        """The values of one filtered column for its menu (see model.autofilter.distinct_values)."""
        from .model.autofilter import distinct_values

        state, sheet = self._sheet(wb, sheet_id)
        af = sheet.autofilter
        if af is None or not (af.c0 <= col <= af.c1):
            raise bad_request("filter.no_such_column", "The sheet has no filter on that column.")
        return distinct_values(state, sheet, af, col, search, max(1, min(int(limit), 5000)))

    def current_region(self, wb: WorkbookHandle, sheet_id: str, r: int, c: int) -> dict[str, int]:
        """The block of data around a cell (where a filter goes when nothing is selected)."""
        from .model.autofilter import current_region

        _state, sheet = self._sheet(wb, sheet_id)
        r0, c0, r1, c1 = current_region(sheet, r, c, self.limits.max_rows)
        return {"r0": r0, "c0": c0, "r1": r1, "c1": c1}

    def _filter_view(self, state: WorkbookState, sheet: SheetState) -> dict[str, Any]:
        from .model.autofilter import effective_hidden, hidden_runs, to_spec

        af = sheet.autofilter
        return {"filter": None if af is None else to_spec(af), "hidden": hidden_runs(effective_hidden(state, sheet))}

    def _filter_changed(self, wb: WorkbookHandle, state: WorkbookState, sheet: SheetState) -> None:
        from .model.autofilter import invalidate

        invalidate(sheet)
        sheet.view_dirty = True
        if any("SUBTOTAL(" in f.upper() or "AGGREGATE(" in f.upper() for s in state.sheets for f in s.formulas.values()):
            self.recalculate(wb)  # totals that skip hidden rows change with the filter

    # -- calculation helpers (E7) -------------------------------------------------------------
    def _calc(self, state: WorkbookState) -> Calculator:
        if state.calc is None:
            state.calc = Calculator(state, self.now, self.calendar)
        return cast(Calculator, state.calc)

    @staticmethod
    def _has_unsaved_results(state: WorkbookState) -> bool:
        return any(getattr(getattr(s.lazy, "source", None), "noval_count", 0) for s in state.sheets)

    @staticmethod
    def _has_formulas(state: WorkbookState) -> bool:
        if state.calc is not None and state.calc.built:
            return bool(state.calc.has_formulas())
        for s in state.sheets:
            if s.formulas or any(k >= 2 for k in s.fkind.values()):
                return True
            src = getattr(s.lazy, "source", None)
            if src is not None and src.formula_count:
                return True
        return False

    def _sync_calc(self, state: WorkbookState, sheet: SheetState, cells: list[tuple[int, int]]) -> None:
        """Keep the dependency graph in step with formula texts that a delta restored (no recalculation)."""
        calc = state.calc
        if calc is None or not calc.built:
            if not any(sheet.formulas.get((r << 14) | c) for r, c in cells):
                return
            calc = self._calc(state)
            calc.ensure_built()  # reads the current formula texts, including the restored ones
            return
        for r, c in cells:
            key = (r << 14) | c
            calc.set_formula(sheet.index, key, sheet.formulas.get(key))
        calc.orphans.clear()  # the delta already restored the spilled cells
        for r, c in cells:
            fk = (sheet.index << 40) | (r << 14) | c
            if fk in calc.candidates:
                calc.adopt_spill(fk)

    def _before_bulk(self, state: WorkbookState) -> None:
        """Load every formula sheet completely BEFORE a bulk write: a later full parse of a lazy sheet
        would overwrite the bulk-written rectangle (only per-cell edits survive a re-parse)."""
        if self._has_formulas(state):
            self._calc(state).ensure_built()

    def _after_bulk(self, state: WorkbookState, sheet: SheetState, r0: int, c0: int, r1: int, c1: int) -> None:
        """A bulk write (range snapshot / columnar) replaced values and formulas in a rectangle:
        re-register its formulas and recompute everything that depends on it. The recomputed
        dependents are derived data: they are not part of the range delta, and undo recomputes them again."""
        if not self._has_formulas(state):
            return
        calc = self._calc(state)
        calc.ensure_built()
        resync_rect(calc, sheet.index, r0, c0, r1, c1)
        calc.recalc(seed_rects=[(sheet.index, r0, c0, r1, c1)])

    def export_xlsx(self, wb: WorkbookHandle, path: Path) -> CompatibilityReport:
        return export_xlsx_file(self._state(wb), path, self.limits)

    def export_csv(self, wb: WorkbookHandle, sheet_id: str, path: Path) -> CompatibilityReport:
        state = self._state(wb)
        sheet = state.sheet(sheet_id)
        if sheet is None:
            raise GridoraEngineError("not_found", "sheet.unknown", "The sheet does not exist.")
        n = write_csv(
            path, sheet.store, state.strings, self.csv_export_encoding,
            self.csv_neutralize_formulas,
        )
        return build_report("export", {"csv.formula_text_neutralized": n})
