"""Contract <-> internal conversion for single cells (shared by get_cells, edits and deltas)."""
from __future__ import annotations

from gridora_contracts.models import Cell, CellValue, DateValue

from ..errors import GridoraEngineError, validation_failed
from .dates import iso_to_serial, serial_to_iso
from .shared import child_text
from .values import BOOL, ERR, ERR_CODES, NOVAL, NUM, STR, to_contract_value
from .workbook import SheetState, WorkbookState

_ERR_INDEX = {c: i for i, c in enumerate(ERR_CODES)}


def make_cell(
    state: WorkbookState, sheet: SheetState, r: int, c: int, tag: int, val: float, style: int
) -> Cell:
    """Contract Cell for one stored slot (tag 0 = empty cell)."""
    styles = state.styles
    v = to_contract_value(tag, val, state.strings)
    fmt = None
    shown = None
    if style and styles is not None:
        if tag == NUM and style < len(styles.xf_is_date) and styles.xf_is_date[style]:
            iso = serial_to_iso(val, state.date_system)
            if iso is not None:
                v = DateValue.model_construct(k="date", iso=iso)
        if style < len(styles.xf_numfmt) and styles.xf_numfmt[style]:
            fmt = str(styles.xf_numfmt[style])
        if tag == NUM and style < len(styles.xf_code) and styles.xf_code[style] and not styles.xf_is_date[style]:
            shown = _shown(val, styles.xf_code[style], state.date_system == "1904")
    key = (r << 14) | c
    text = sheet.formulas.get(key) if sheet.formulas else None
    if text is None and sheet.fkind and sheet.fkind.get(key) == 3:
        text = child_text(sheet, key)
    return Cell.model_construct(
        r=r, c=c, v=v, f=None if text is None else "=" + text, s=style or None, t=fmt, d=shown
    )


def _shown(val: float, code: str | None, date1904: bool) -> str | None:
    """The number as its format shows it (None when the format cannot be applied)."""
    from ..formula.numfmt import format_value

    try:
        return format_value(val, code or "", date1904)
    except Exception:  # noqa: BLE001 - an unusual format code: the grid then shows the plain number
        return None


def read_cell(state: WorkbookState, sheet: SheetState, r: int, c: int) -> Cell:
    tag, val, style = sheet.store.get(r, c)
    return make_cell(state, sheet, r, c, tag, val, style)


def _own_date_style(state: WorkbookState, style: int) -> int | None:
    """The cell's own look with a date number format, made when the workbook has none yet (None: cannot)."""
    from ..formatting import table_of
    from ..xlsx import styles as xs

    try:
        return xs.derive(table_of(state), style, {"number_format": "yyyy-mm-dd"})
    except GridoraEngineError:  # formats of this workbook cannot be read safely / too many formats
        return None


def internal_value(
    state: WorkbookState, v: CellValue | None, style: int, *, make_date_style: bool = False
) -> tuple[int, float, int]:
    """(tag, val, style) for a contract value. A DateValue needs a date format: with `make_date_style` a workbook
    that has none yet gets one (the cell's own look plus yyyy-mm-dd, so typing a date works in a new file or a
    CSV); without it the caller gets edit.date_needs_format. A workbook that has date formats uses its first."""
    if v is None:
        return 0, 0.0, style
    if v.k == "num":
        return NUM, v.n, style
    if v.k == "str":
        return STR, float(state.strings.intern(v.s)), style
    if v.k == "bool":
        return BOOL, 1.0 if v.b else 0.0, style
    if v.k == "err":
        return ERR, float(_ERR_INDEX[v.e]), style
    # date
    styles = state.styles
    if make_date_style and (styles is None or not any(styles.xf_is_date)):
        made = _own_date_style(state, style)
        if made is not None:
            style, styles = made, state.styles
    if styles is None or not any(styles.xf_is_date):
        raise validation_failed(
            "edit.date_needs_format", "This workbook has no date format to display a date with."
        )
    if not (0 < style < len(styles.xf_is_date) and styles.xf_is_date[style]):
        style = styles.xf_is_date.index(True)
    try:
        return NUM, iso_to_serial(v.iso, state.date_system), style
    except ValueError:
        raise validation_failed("edit.invalid_date", "The date value is not valid.") from None


def cell_to_internal(
    state: WorkbookState, cell: Cell
) -> tuple[int, float, int, str | None]:
    """(tag, val, style, formula text without '=') from a Cell of a delta (trusted shape)."""
    tag, val, style = internal_value(state, cell.v, cell.s or 0)
    text = None
    if cell.f:
        text = cell.f.removeprefix("=")
        if tag == 0:
            tag = NOVAL
    return tag, val, style, text
