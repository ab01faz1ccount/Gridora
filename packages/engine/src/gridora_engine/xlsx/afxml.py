"""A sheet's <autoFilter>: reading the one a file has, writing the one the person set.

Only value filters are understood (`<filters>` with `<filter val>`, `blank`, and day-level
`<dateGroupItem>`). A file whose filter uses anything else (custom conditions, top 10, colour, dynamic
dates ...) still opens: its filter is shown with its arrows and rows, but marked `locked`, so this app
never rewrites what it cannot represent. Excel writes the rows a filter hides as hidden rows; the
exporter does the same.
"""
from __future__ import annotations

import re
from typing import Any

from ..model.autofilter import BLANK, MAX_KEYS, AutoFilter, Criterion, distinct_values
from ..model.dates import iso_to_serial, serial_to_iso
from ..model.workbook import SheetState, WorkbookState
from .cellparse import parse_ref
from .textenc import col_letters, xml_escape

_XML_BAD = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
_AFTER_AUTOFILTER = re.compile(
    rb"<(?:sortState|dataConsolidate|customSheetViews|mergeCells|phoneticPr|conditionalFormatting|"
    rb"dataValidations|hyperlinks|printOptions|pageMargins|pageSetup|headerFooter|rowBreaks|colBreaks|"
    rb"customProperties|cellWatches|ignoredErrors|smartTags|drawing|legacyDrawing|legacyDrawingHF|"
    rb"drawingHF|picture|oleObjects|controls|webPublishItems|tableParts|extLst)\b"
)
_AFTER_MERGE = re.compile(
    rb"<(?:phoneticPr|conditionalFormatting|dataValidations|hyperlinks|printOptions|pageMargins|pageSetup|headerFooter|"
    rb"rowBreaks|colBreaks|customProperties|cellWatches|ignoredErrors|smartTags|drawing|legacyDrawing|legacyDrawingHF|"
    rb"drawingHF|picture|oleObjects|controls|webPublishItems|tableParts|extLst)\b"
)
_AUTOFILTER = re.compile(rb"<autoFilter\b[^>]*?/>|<autoFilter\b.*?</autoFilter>", re.DOTALL)


def from_features(raw: dict[str, Any], date_system: str) -> AutoFilter | None:
    """The filter a file declares (`raw` is what the sheet scan collected), or None when its range is unreadable."""
    a, _, b = str(raw.get("ref", "")).replace("$", "").partition(":")
    try:
        r0, c0 = parse_ref(a)
        r1, c1 = parse_ref(b or a)
    except (ValueError, OverflowError):
        return None
    if r1 < r0 or c1 < c0:
        return None
    af = AutoFilter(r0, c0, r1, c1, locked=bool(raw.get("locked")))
    total = 0
    for cid, col in sorted(raw.get("cols", {}).items()):
        c = c0 + cid
        if col["locked"] or c > c1:
            af.locked = True
            continue
        keys: dict[str, str] = dict(col["keys"])
        for y, m, d in col["dates"]:
            try:
                serial = int(iso_to_serial(f"{y:04d}-{m:02d}-{d:02d}", date_system))  # type: ignore[arg-type]
            except ValueError:
                af.locked = True
                break
            keys[f"d:{serial}"] = f"{y:04d}-{m:02d}-{d:02d}"
        total += len(keys)
        if total > MAX_KEYS:
            af.locked = True
            break
        if keys:
            af.criteria[c] = Criterion(keys)
    return af


def _included(state: WorkbookState, sheet: SheetState, af: AutoFilter, col: int, crit: Criterion) -> dict[str, str]:
    """The values a column accepts, as an explicit list (an 'all except' filter is resolved against the data)."""
    if not crit.exclude:
        return dict(crit.keys)
    everything = AutoFilter(af.r0, af.c0, af.r1, af.c1)
    out: dict[str, str] = {}
    for e in distinct_values(state, sheet, everything, col, limit=MAX_KEYS)["entries"]:
        if e["key"] not in crit.keys:
            out[e["key"]] = e["label"]
    return out


def autofilter_xml(state: WorkbookState, sheet: SheetState) -> bytes:
    """The <autoFilter> element for the sheet's filter (b"" when it has none)."""
    af = sheet.autofilter
    if af is None:
        return b""
    cols = []
    for c, crit in sorted(af.criteria.items()):
        keys = _included(state, sheet, af, c, crit)
        if not keys:
            continue
        items = []
        for k, label in keys.items():
            if k == BLANK:
                continue
            if k.startswith("d:"):
                iso = serial_to_iso(float(k[2:]), state.date_system)
                if iso is not None and len(iso) >= 10:
                    y, m, d = (int(x) for x in iso[:10].split("-"))
                    items.append(f'<dateGroupItem year="{y}" month="{m}" day="{d}" dateTimeGrouping="day"/>')
            else:
                items.append(f'<filter val="{xml_escape(_XML_BAD.sub("", label))}"/>')
        blank = ' blank="1"' if BLANK in keys else ""
        cols.append(f'<filterColumn colId="{c - af.c0}"><filters{blank}>{"".join(items)}</filters></filterColumn>')
    ref = f"{col_letters(af.c0)}{af.r0 + 1}:{col_letters(af.c1)}{af.r1 + 1}"
    return f'<autoFilter ref="{ref}">{"".join(cols)}</autoFilter>'.encode()


_MERGECELLS = re.compile(rb"<mergeCells\b[^>]*?/>|<mergeCells\b.*?</mergeCells>", re.DOTALL)


def merge_cells_xml(merges: list[tuple[int, int, int, int]]) -> bytes:
    """The sheet's <mergeCells> element for these ranges (b"" when none are left)."""
    if not merges:
        return b""
    body = "".join(f'<mergeCell ref="{col_letters(c0)}{r0 + 1}:{col_letters(c1)}{r1 + 1}"/>' for r0, c0, r1, c1 in merges)
    return f'<mergeCells count="{len(merges)}">{body}</mergeCells>'.encode()


def patch_merges(tail: bytes, element: bytes) -> bytes:
    """The bytes after </sheetData> with <mergeCells> replaced by `element` (b"" removes it); a sheet that had none gets
    it in the schema's place (after the filter and sort elements, before conditional formats and the rest)."""
    m = _MERGECELLS.search(tail)
    if m:
        return tail[: m.start()] + element + tail[m.end():]
    if not element:
        return tail
    nxt = _AFTER_MERGE.search(tail)
    pos = nxt.start() if nxt else tail.rfind(b"</worksheet>")
    if pos < 0:
        pos = len(tail)
    return tail[:pos] + element + tail[pos:]


def patch_tail(tail: bytes, element: bytes) -> bytes:
    """The bytes after </sheetData> with the sheet's <autoFilter> replaced, added (in schema order) or removed."""
    m = _AUTOFILTER.search(tail)
    if m:
        return tail[: m.start()] + element + tail[m.end():]
    if not element:
        return tail
    nxt = _AFTER_AUTOFILTER.search(tail)
    pos = nxt.start() if nxt else tail.rfind(b"</worksheet>")
    if pos < 0:
        pos = len(tail)
    return tail[:pos] + element + tail[pos:]
