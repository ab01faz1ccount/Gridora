"""Cell formatting: change the look of a range (bold, fonts, colours, number formats ...).

A format is an index (`Cell.s`) into the workbook's cell formats. Changing a cell's look finds or makes
the format that has the wanted properties and stores its index in the cell; values and formulas stay.
"""
from __future__ import annotations

from dataclasses import fields
from typing import TYPE_CHECKING, Any

from gridora_contracts.models import BorderEdge, CellPatchDelta, Range
from gridora_contracts.models import StyleInfo as StyleOut

from .errors import validation_failed
from .model.cellview import read_cell
from .model.edits import set_cell, snapshot
from .model.workbook import Props, StyleInfo
from .xlsx import styles as xs

if TYPE_CHECKING:
    from gridora_contracts.protocols import WorkbookHandle

    from .engine import GridoraEngine

MAX_FORMAT_CELLS = 50_000
_KEYS = {f.name for f in fields(Props)}
_SIDES = ("left", "right", "top", "bottom")
_EDGE_STYLES = ("thin", "medium", "thick", "dashed", "dotted", "double", "hair")


def _edge_out(e: tuple[str, str | None] | None) -> BorderEdge | None:
    return None if e is None else BorderEdge(style=e[0], color=e[1])


def _edge_in(e: BorderEdge | None) -> tuple[str, str | None] | None:
    return None if e is None else (e.style, e.color)


def table_of(state: Any) -> StyleInfo:
    """The workbook's cell formats; a workbook with none of its own (CSV) gets the default one."""
    if state.styles is None or not state.styles.xf_numfmt:
        state.styles = xs.default_table()
    return state.styles  # type: ignore[no-any-return]


def to_out(table: StyleInfo, xf: int) -> StyleOut:
    p = xs.props_of(table, xf)
    base = None if xf < table.n_imported else table.derived[xf - table.n_imported].root
    return StyleOut(
        id=xf, number_format=p.number_format, bold=p.bold, italic=p.italic, underline=p.underline, strike=p.strike,
        font_name=p.font_name, font_size=p.font_size, font_color=p.font_color, fill_color=p.fill_color,
        halign=p.halign, wrap=p.wrap, base_id=base,
        border_left=_edge_out(p.border_left), border_right=_edge_out(p.border_right),
        border_top=_edge_out(p.border_top), border_bottom=_edge_out(p.border_bottom),
    )


def ensure_from_delta(state: Any, specs: list[StyleOut]) -> None:
    table = table_of(state)
    xs.ensure_derived(table, [
        (s.id, s.base_id or 0, Props(
            number_format=s.number_format, bold=s.bold, italic=s.italic, underline=s.underline,
            font_name=s.font_name, font_size=s.font_size, font_color=s.font_color, fill_color=s.fill_color,
            halign=s.halign, wrap=s.wrap,
            border_left=_edge_in(s.border_left), border_right=_edge_in(s.border_right),
            border_top=_edge_in(s.border_top), border_bottom=_edge_in(s.border_bottom),
        )) for s in specs
    ])


def _clean(change: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in change.items():
        if k not in _KEYS:
            raise validation_failed("format.unknown_property", "This formatting property does not exist.")
        if k in ("bold", "italic", "underline", "strike", "wrap"):
            v = bool(v)  # None puts the default (off) back
        elif k == "number_format" and v in ("", "General"):
            v = None
        elif k == "number_format" and v is not None and (not isinstance(v, str) or len(v) > 255):
            raise validation_failed("format.bad_number_format", "A number format is text of at most 255 characters.")
        elif k in ("font_color", "fill_color") and v is not None:
            v = str(v).upper()
        out[k] = v
    return out


def _border_plan(spec: dict[str, Any], rng: Range, rtl: bool = False) -> Any:
    """For a border request: a function (row, col) -> {side: edge or None} with the sides to set on that cell."""
    preset = spec.get("preset")
    style = spec.get("style") or "thin"
    color = spec.get("color")
    if preset not in ("all", "outer", "top", "bottom", "left", "right", "inside", "none") or style not in _EDGE_STYLES:
        raise validation_failed("format.bad_border", "This border is not one of the supported kinds.")
    if color is not None:
        color = str(color).upper()
    edge = (style, color)

    def sides(r: int, c: int) -> dict[str, Any]:
        top, bottom, left, right = r == rng.r0, r == rng.r1, c == rng.c0, c == rng.c1
        if rtl:  # columns run right to left: the first column is on the screen's right-hand side
            left, right = right, left
        if preset == "none":
            return dict.fromkeys(_SIDES)
        if preset == "all":
            return dict.fromkeys(_SIDES, edge)
        out: dict[str, Any] = {}
        if preset == "outer":
            want = {"top": top, "bottom": bottom, "left": left, "right": right}
        elif preset == "inside":
            want = {"top": not top, "bottom": not bottom, "left": not left, "right": not right}
        else:
            want = {preset: {"top": top, "bottom": bottom, "left": left, "right": right}[preset]}
        for side, on in want.items():
            if on:
                out[side] = edge
        return out

    return sides


def format_cells(engine: GridoraEngine, wb: WorkbookHandle, rng: Range, change: dict[str, Any]) -> CellPatchDelta:
    state, sheet = engine._sheet(wb, rng.sheet_id)
    limits = engine.limits
    if not (0 <= rng.r0 <= rng.r1 < limits.max_rows and 0 <= rng.c0 <= rng.c1 < limits.max_cols):
        raise validation_failed("format.out_of_range", "The range lies outside the sheet.")
    if (rng.r1 - rng.r0 + 1) * (rng.c1 - rng.c0 + 1) > MAX_FORMAT_CELLS:
        raise validation_failed("format.too_large", "Format at most 50,000 cells at a time.")
    change = dict(change)
    borders = change.pop("borders", None)
    plan_edges = _border_plan(borders, rng, bool(getattr(sheet, "rtl", False))) if borders else None
    change = _clean(change)
    if not change and plan_edges is None:
        raise validation_failed("format.empty", "There is nothing to change.")
    table = table_of(state)
    engine._load_for_edit(sheet, list(range(rng.r0, rng.r1 + 1)))
    before = []
    plan: dict[Any, int] = {}
    cells = [(r, c) for r in range(rng.r0, rng.r1 + 1) for c in range(rng.c0, rng.c1 + 1)]
    for r, c in cells:
        before.append(read_cell(state, sheet, r, c))
        tag, val, style, text = snapshot(sheet, r, c)
        edges = plan_edges(r, c) if plan_edges else {}
        key = (style, tuple(sorted(edges.items(), key=lambda kv: kv[0])))
        if key not in plan:
            plan[key] = xs.derive(table, style, {**change, **{f"border_{k}": v for k, v in edges.items()}})
        if plan[key] != style:
            set_cell(sheet, r, c, (tag, val, plan[key], text))
    after = [read_cell(state, sheet, r, c) for r, c in cells]
    used = {c.s for c in after if c.s} | {c.s for c in before if c.s}
    made = [to_out(table, i) for i in sorted(used) if i >= table.n_imported]
    return CellPatchDelta(sheet_id=sheet.id, before=before, after=after, styles=made)


def paste_formats(engine: GridoraEngine, wb: WorkbookHandle, src: Range, dst: Range) -> CellPatchDelta:
    """Copy each source cell's look (its format id, so fonts, colours, borders and number format all come along)
    onto the target, cell by cell in the same order. Values and formulas of the target stay."""
    state, sheet = engine._sheet(wb, dst.sheet_id)
    _state, src_sheet = engine._sheet(wb, src.sheet_id)  # may be another sheet of the same workbook
    lim = engine.limits
    for g in (src, dst):
        if not (0 <= g.r0 <= g.r1 < lim.max_rows and 0 <= g.c0 <= g.c1 < lim.max_cols):
            raise validation_failed("format.out_of_range", "The range lies outside the sheet.")
    sh, sw = src.r1 - src.r0 + 1, src.c1 - src.c0 + 1
    th, tw = dst.r1 - dst.r0 + 1, dst.c1 - dst.c0 + 1
    tiled = (th > sh or tw > sw) and th % sh == 0 and tw % sw == 0
    h, w = (th, tw) if tiled else (min(sh, lim.max_rows - dst.r0), min(sw, lim.max_cols - dst.c0))
    if h * w > MAX_FORMAT_CELLS:
        raise validation_failed("format.too_large", "Format at most 50,000 cells at a time.")
    engine._load_for_edit(src_sheet, list(range(src.r0, src.r1 + 1)))
    engine._load_for_edit(sheet, list(range(dst.r0, dst.r0 + h)))
    looks = {
        (i, j): snapshot(src_sheet, src.r0 + i, src.c0 + j)[2] for i in range(sh) for j in range(sw)
    }
    cells = [(dst.r0 + i, dst.c0 + j, looks[(i % sh, j % sw)]) for i in range(h) for j in range(w)]
    before = [read_cell(state, sheet, r, c) for r, c, _s in cells]
    for r, c, style in cells:
        tag, val, old, text = snapshot(sheet, r, c)
        if old != style:
            set_cell(sheet, r, c, (tag, val, style, text))
    after = [read_cell(state, sheet, r, c) for r, c, _s in cells]
    table = table_of(state)
    used = {c.s for c in after if c.s} | {c.s for c in before if c.s}
    made = [to_out(table, i) for i in sorted(used) if i >= table.n_imported]
    return CellPatchDelta(sheet_id=sheet.id, before=before, after=after, styles=made)
