"""export_xlsx: patch edited rows into the original package; new package for CSV workbooks."""
from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any

from gridora_contracts.models import CompatibilityReport

from ..compat.report import Hit, build_report
from ..errors import unsupported_workbook
from ..formula.parser import Func, walk
from ..limits import ResourceLimits
from ..model.workbook import SheetState, WorkbookState
from ..package.parts import PackageModel, Part, resolve_target
from ..package.zipout import write_parts
from . import refshift, risks
from .cellparse import parse_ref
from .newpackage import write_new_package
from .refshift import Shift
from .relayout import relaid_chunks
from .rowpatch import sheet_chunks
from .sheetsource import SheetSource
from .styles import patch_styles
from .textenc import col_letters

_CALCPR = re.compile(rb"<calcPr\b([^>]*?)(/?)>")
_AFTER_CALCPR = re.compile(
    rb"<(?:oleSize|customWorkbookViews|pivotCaches|smartTagPr|smartTagTypes|webPublishing|"
    rb"fileRecoveryPr|webPublishObjects|extLst)\b"
)


def _add(hits: dict[str, Hit], code: str, n: int = 1, where: str | None = None) -> None:
    h = hits.setdefault(code, Hit(0, []))
    h.count += n
    if where and len(h.locations) < 50:
        h.locations.append(where)


def export_xlsx_file(state: WorkbookState, path: Path, limits: ResourceLimits) -> CompatibilityReport:
    hits: dict[str, Hit] = {}
    model = state.package
    if model is None:
        n = write_new_package(state, path)
        _add(hits, "xlsx.generated_from_csv")
        if n:
            _add(hits, "xlsx.inline_strings", n)
        return build_report("export", hits)
    assert isinstance(model, PackageModel)
    parts = [replace(p) for p in model.parts]
    by_name = {p.name: p for p in parts}
    edited = [s for s in state.sheets if not s.added and (s.dirty or s.bulk_rects or s.restructured or s.view_dirty or s.merges_dirty or s.validations_dirty or s.cond_formats_dirty or s.row_heights_dirty)]
    inline = 0
    cf_looks: list[Any] = []
    for sheet in state.sheets:
        if sheet.cond_formats_dirty:
            from .cfxml import new_looks

            cf_looks += [x for x in new_looks(sheet.cond_formats or []) if x not in cf_looks]
    dxf_base = 0
    if cf_looks:
        from .cfxml import count_dxfs

        dxf_base = count_dxfs(model.read(_styles_part(model)))
    surrounds = {s.id: f for s in state.sheets if not s.added and (f := _surround(state, s)) is not None}
    edited += [s for s in state.sheets if s not in edited and s.id in surrounds and _refers_to_moved(s, surrounds[s.id])]
    for sheet in edited:
        part = by_name[sheet.part_name]
        src = _source_of(sheet)
        part.state = "dirty"
        part.producer = _producer(src, sheet, state, dxf_base, cf_looks, surrounds.get(sheet.id))
        inline += _inline_strings(sheet)
    if edited or state.sheets_dirty:
        if inline:
            _add(hits, "xlsx.inline_strings", inline)
        formulas_total = sum(_formula_cells(s) for s in state.sheets)
        if formulas_total:
            _formula_findings(state, hits)
            # Excel would recompute Jalali/Hijri date formulas as Gregorian and silently change the dates, so
            # when such formulas exist the saved results are kept and the report says so.
            if "formula.calendar_mode" not in hits and _set_full_calc(model, parts):
                _add(hits, "xlsx.full_calc_on_load_set")
        if (_formulas_changed(edited) or state.sheets_dirty) and _drop_calc_chain(model, parts):
            _add(hits, "xlsx.calc_chain_dropped")
        for code, h in risks.assess(model, state).items():
            hits[code] = h
    if state.sheets_dirty:
        _patch_sheet_list(model, parts, state)
    if state.styles is not None and (state.styles.derived or state.styles.new_codes or cf_looks):
        _patch_styles(model, parts, state, cf_looks)
    if model.kind in ("xlsm", "xltm"):
        _add(hits, "xlsx.macro_enabled_extension")
    for fnd in state.findings:
        for code, n in fnd.counts.items():
            _add(hits, code, n)
    write_parts(model, parts, path)
    PackageModel.open(path, limits).close()  # never leave a file our own reader cannot open
    return build_report("export", hits)


_DATE_FUNCS = frozenset({"YEAR", "MONTH", "DAY", "DATE", "EDATE", "EOMONTH", "DATEDIF", "DATEVALUE", "TEXT"})


def _formula_findings(state: WorkbookState, hits: dict[str, Hit]) -> None:
    """Fills `hits`; the caller reads hits["formula.calendar_mode"] to decide about fullCalcOnLoad."""
    calc = state.calc
    if calc is None or not calc.built:
        return
    f = calc.findings()
    cannot = set(calc.frozen) | calc.stale
    if cannot:
        _add(hits, "xlsx.cached_values_stale", len(cannot))
        locs = hits["xlsx.cached_values_stale"].locations
        for fk in sorted(cannot):
            name = state.sheets[fk >> 40].name
            if name not in locs and len(locs) < 50:
                locs.append(name)
    if f["counts"].get("unsupported_function"):
        _add(hits, "formula.unsupported_function", f["counts"]["unsupported_function"])
    if f["circular"]:
        _add(hits, "formula.circular", f["circular"])
    if calc.calendar != "gregorian":
        n = sum(1 for ast in calc.asts.values() if any(isinstance(x, Func) and x.name in _DATE_FUNCS for x in walk(ast)))
        if n:
            _add(hits, "formula.calendar_mode", n)


def _source_of(sheet: SheetState) -> SheetSource:
    lazy = sheet.lazy
    src = getattr(lazy, "source", None)
    if lazy is None or src is None or getattr(lazy, "eager", True) or getattr(lazy, "fell_back", True) or not src.indexed:
        raise unsupported_workbook(
            "export.sheet_not_patchable",
            "This sheet's XML layout cannot be patched safely, so edits to it cannot be exported yet.",
        )
    assert isinstance(src, SheetSource)
    return src


def _producer(src: SheetSource, sheet: SheetState, state: WorkbookState, dxf_base: int = 0,
              cf_looks: list[Any] | None = None,
              surround: Callable[[bytes], bytes] | None = None) -> Callable[[], Iterator[bytes]]:
    new_dim = None if sheet.restructured else _new_dimension(src, sheet)
    from .afxml import merge_cells_xml

    merge_el = merge_cells_xml(sheet.merges) if sheet.merges_dirty else None  # b"" removes the element
    from .dvxml import xml_of

    dv_el = xml_of(sheet.validations or []) if sheet.validations_dirty else None
    from .cfxml import xml_of as cf_xml

    cf_el = cf_xml(sheet.cond_formats or [], dxf_base, cf_looks or []) if sheet.cond_formats_dirty else None
    if sheet.restructured:
        return lambda: relaid_chunks(src, sheet, state.strings, state, surround, merge_el, dv_el, cf_el)
    rh = None
    if sheet.row_heights_dirty:
        want = sheet.row_heights or {}
        rh = {r: (want.get(r),) for r in set(want) | set(src.row_heights) if want.get(r) != src.row_heights.get(r)}
    if not sheet.view_dirty:
        return lambda: sheet_chunks(src, sheet, state.strings, new_dim, None, None, merge_el, dv_el, cf_el, rh, surround)
    from ..model.autofilter import effective_hidden
    from .afxml import autofilter_xml

    desired = effective_hidden(state, sheet)
    changed = {r: r in desired for r in desired ^ set(src.hidden_rows)}  # rows whose hidden state differs from the file
    element = autofilter_xml(state, sheet)
    return lambda: sheet_chunks(src, sheet, state.strings, new_dim, changed, element, merge_el, dv_el, cf_el, rh, surround)


def _surround(state: WorkbookState, sheet: SheetState) -> Callable[[bytes], bytes] | None:
    """Replays the row / column moves of this session on the XML around a sheet's cells: its own merges, rules and
    links, and formulas in them that point at another sheet which moved."""
    names = {s.id: s.name for s in state.sheets}
    shifts = [Shift(axis, op, at, n, names[sid]) for sid, axis, op, at, n in state.shift_log if sid in names]
    if not shifts:
        return None
    own = sheet.name

    def apply(data: bytes) -> bytes:
        for shift in shifts:
            data = refshift.sheet_xml(data, shift, own)
        return data

    return apply


def _refers_to_moved(sheet: SheetState, surround: Callable[[bytes], bytes]) -> bool:
    """Does this (otherwise untouched) sheet need rewriting because of a move elsewhere?"""
    src = getattr(sheet.lazy, "source", None)
    if not isinstance(src, SheetSource) or src.mm is None or not src.indexed:
        return False
    head, tail = bytes(src.mm[: src.sheetdata_start]), bytes(src.mm[src.close_end : src.size])
    return surround(head) != head or surround(tail) != tail


def _new_dimension(src: SheetSource, sheet: SheetState) -> str | None:
    """A new <dimension ref> only if edits extend the used range beyond the original one."""
    dim = src.features.dimension
    rows, cols = sheet.store.used_size()
    try:
        a, _, b = dim.partition(":")
        r0, c0 = parse_ref(a)
        r1, c1 = parse_ref(b or a)
    except (ValueError, OverflowError):
        return None
    if rows - 1 <= r1 and cols - 1 <= c1:
        return None
    return f"{col_letters(c0)}{r0 + 1}:{col_letters(max(c1, cols - 1))}{max(r1, rows - 1) + 1}"


def _formula_cells(sheet: SheetState) -> int:
    src = getattr(sheet.lazy, "source", None)
    return max(src.formula_count if src is not None else 0, len(sheet.formulas))


def _inline_strings(sheet: SheetState) -> int:
    """Edited text cells written as inline strings (per-cell edits plus bulk rectangles)."""
    n = 0
    if sheet.restructured:  # the whole sheet is regenerated: every text cell is written inline
        for ch in sheet.store.chunks.values():
            n += ch.tags.count(2)
        return n
    for k in sheet.dirty:
        r, c = k >> 14, k & 0x3FFF
        if k not in sheet.formulas and sheet.store.get(r, c)[0] == 2 and not any(
            a <= r <= b and x <= c <= y for a, x, b, y in sheet.bulk_rects
        ):
            n += 1
    for r0, c0, r1, c1 in sheet.bulk_rects:
        for c in range(c0, c1 + 1):
            tags, _v, _s = sheet.store.column_arrays(c, r0, r1)
            n += tags.count(2)
    return n


def _formulas_changed(edited: list[SheetState]) -> bool:
    for s in edited:
        if s.bulk_formulas_changed or s.restructured:
            return True
        for k in s.dirty:
            if s.orig[k][3] != s.formulas.get(k):
                return True
    return False


def _styles_part(model: PackageModel) -> str:
    for r in model.relationships(model.workbook_part):
        if not r.external and r.type.rsplit("/", 1)[-1] == "styles":
            name = model.actual_name(resolve_target(model.workbook_part, r.target))
            if name is not None:
                return name
    raise unsupported_workbook("export.styles_not_patchable", "This workbook has no cell format part to extend.")


def _patch_styles(model: PackageModel, parts: list[Part], state: WorkbookState, cf_looks: list[Any] | None = None) -> None:
    """Append the formats made since import to styles.xml (existing entries never change); the looks of new
    conditional formats go into <dxfs> the same way."""
    name = _styles_part(model)
    if state.styles is None:
        raise unsupported_workbook("export.styles_not_patchable", "This workbook has no cell format part to extend.")
    part = next(p for p in parts if p.name == name)
    data = patch_styles(model.read(name), state.styles)
    if cf_looks:
        from .cfxml import dxf_xml, patch_dxfs

        data = patch_dxfs(data, [dxf_xml(x) for x in cf_looks])
    part.data, part.state = data, "dirty"


def _set_full_calc(model: PackageModel, parts: list[Part]) -> bool:
    """Ask Excel to recalculate everything on open (patching only calcPr in workbook.xml)."""
    part = next(p for p in parts if p.name == model.workbook_part)
    data = model.read(part.name)
    m = _CALCPR.search(data)
    if m:
        attrs = m.group(1)
        if b"fullCalcOnLoad" in attrs:
            attrs = re.sub(rb'fullCalcOnLoad="[^"]*"', b'fullCalcOnLoad="1"', attrs)
        else:
            attrs = attrs.rstrip() + b' fullCalcOnLoad="1"' if not attrs.endswith(b" ") else attrs + b'fullCalcOnLoad="1"'
        new = b"<calcPr" + attrs + m.group(2) + b">"
        out = data[: m.start()] + new + data[m.end():]
    else:
        if re.search(rb"<\w+:workbook\b", data):
            return False  # prefixed namespace: not patched
        nxt = _AFTER_CALCPR.search(data)
        pos = nxt.start() if nxt else data.rfind(b"</workbook>")
        if pos < 0:
            return False
        out = data[:pos] + b'<calcPr fullCalcOnLoad="1"/>' + data[pos:]
    part.data, part.state = out, "dirty"
    return True


def _drop_calc_chain(model: PackageModel, parts: list[Part]) -> bool:
    """calcChain lists formula cells; a stale chain makes Excel report corruption, so it is dropped
    together with its relationship and content-type override (Excel rebuilds it)."""
    chain = None
    rels = model.relationships(model.workbook_part)
    for r in rels:
        if not r.external and r.type.rsplit("/", 1)[-1] == "calcChain":
            chain = model.actual_name(resolve_target(model.workbook_part, r.target))
    if chain is None:
        return False
    by_name = {p.name: p for p in parts}
    by_name[chain].state = "dropped"
    from ..package.parts import CONTENT_TYPES, rels_name_for

    rn = rels_name_for(model.workbook_part)
    rp = by_name[model.actual_name(rn) or rn]
    data = model.read(rp.name)
    rp.data, rp.state = re.sub(rb"<Relationship\b[^>]*calcChain[^>]*/>", b"", data), "dirty"
    cp = by_name[CONTENT_TYPES]
    cdata = model.read(CONTENT_TYPES)
    cp.data, cp.state = re.sub(rb"<Override\b[^>]*calcChain[^>]*/>", b"", cdata), "dirty"
    return True


# -- the sheet list (added, deleted, renamed, hidden, moved sheets) --------------------------------------------------
_SHEET_EL = re.compile(rb"<(\w+:)?sheet\b([^>]*?)/>")
_SHEETS_BLOCK = re.compile(rb"(<(?:\w+:)?sheets\b[^>]*>)(.*?)(</(?:\w+:)?sheets>)", re.DOTALL)
WS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"
WS_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"


def _current(model: PackageModel, parts: list[Part], name: str) -> bytes:
    part = next(p for p in parts if p.name == name)
    return part.data if part.data is not None else model.read(name)


def _attr(attrs: bytes, name: str) -> str | None:
    m = re.search(rb'(?:^|\s)(?:\w+:)?' + name.encode() + rb'="([^"]*)"', attrs)
    return m.group(1).decode() if m else None


def _patch_sheet_list(model: PackageModel, parts: list[Part], state: WorkbookState) -> None:
    """Rewrite <sheets> of workbook.xml (names, order, visibility), the worksheet relationships and content types, drop
    the parts of deleted sheets and add the parts of new ones. Everything else in workbook.xml stays as it is."""
    import posixpath

    from ..package.parts import CONTENT_TYPES, rels_name_for
    from ..package.parts import Part as NewPart
    from ..xlsx.newpackage import _sheet_chunks
    from .textenc import xml_escape
    from .workbookxml import R_NS

    wb_name = model.workbook_part
    rels_name = model.actual_name(rels_name_for(wb_name)) or rels_name_for(wb_name)
    wb = _current(model, parts, wb_name)
    m = _SHEETS_BLOCK.search(wb)
    if m is None:
        raise unsupported_workbook("export.sheets_not_patchable", "The sheet list of this workbook cannot be rewritten.")
    prefix = (re.match(rb"<(\w+:)?", m.group(1)).group(1) or b"").decode()  # type: ignore[union-attr]
    rels = {r.id: r for r in model.relationships(wb_name)}
    by_part: dict[str, tuple[str, str]] = {}  # part name -> (sheetId, rId) as the file has them
    rid_prefix = "r"
    for el in _SHEET_EL.finditer(m.group(2)):
        rid = _attr(el.group(2), "id") or ""
        sid = _attr(el.group(2), "sheetId") or ""
        mm = re.search(rb"\s(\w+):id=", el.group(2))
        if mm:
            rid_prefix = mm.group(1).decode()
        rel = rels.get(rid)
        if rel is not None and not rel.external:
            part = model.actual_name(resolve_target(wb_name, rel.target))
            if part:
                by_part[part] = (sid, rid)
    keep = {s.part_name for s in state.sheets if not s.added}
    used_ids = {int(v[0]) for v in by_part.values() if v[0].isdigit()}
    used_rids = set(rels)
    used_names = {p.name.casefold() for p in parts}
    # openpyxl-style files declare the relationship prefix on each <sheet>, not on the root: declare it again where
    # we write the attribute, or the rewritten list is not well-formed XML
    root_tag = re.search(rb"<(?:\w+:)?workbook\b[^>]*>", wb)
    declared = root_tag is not None and f"xmlns:{rid_prefix}=".encode() in root_tag.group(0)
    ns_decl = "" if declared else f' xmlns:{rid_prefix}="{R_NS}"'
    elems: list[bytes] = []
    new_rels: list[bytes] = []
    new_types: list[bytes] = []
    added: list[Part] = []
    for sheet in state.sheets:
        if sheet.added:
            n = 1
            while f"xl/worksheets/sheet{n}.xml".casefold() in used_names:
                n += 1
            part = f"xl/worksheets/sheet{n}.xml"
            used_names.add(part.casefold())
            sid_n = max(used_ids, default=0) + 1
            used_ids.add(sid_n)
            k = 1
            while f"rId{k}" in used_rids:
                k += 1
            rid = f"rId{k}"
            used_rids.add(rid)
            sid = str(sid_n)
            target = posixpath.relpath(part, posixpath.dirname(wb_name) or ".")
            new_rels.append(f'<Relationship Id="{rid}" Type="{WS_REL}" Target="{target}"/>'.encode())
            new_types.append(f'<Override PartName="/{part}" ContentType="{WS_TYPE}"/>'.encode())
            np = NewPart(part, "added")
            np.producer = (lambda sh=sheet: _sheet_chunks(sh, state))
            added.append(np)
        else:
            sid, rid = by_part[sheet.part_name]
        st = {"hidden": ' state="hidden"', "very_hidden": ' state="veryHidden"'}.get(sheet.visible, "")
        elems.append(f'<{prefix}sheet name="{xml_escape(sheet.name)}" sheetId="{sid}"{st}{ns_decl} {rid_prefix}:id="{rid}"/>'.encode())
    out = wb[: m.start()] + m.group(1) + b"".join(elems) + m.group(3) + wb[m.end():]
    out = re.sub(rb'(<(?:\w+:)?workbookView\b[^>]*?)\s(?:activeTab|firstSheet)="\d+"', rb"\1", out)
    out = re.sub(rb'(<(?:\w+:)?workbookView\b[^>]*?)\s(?:activeTab|firstSheet)="\d+"', rb"\1", out)
    wp = next(p for p in parts if p.name == wb_name)
    wp.data, wp.state = out, "dirty"

    dropped = [n for n in by_part if n not in keep]
    dropped_rids = {v[1] for n, v in by_part.items() if n not in keep}
    for p in parts:
        if p.name in dropped:
            p.state = "dropped"
    rd = _current(model, parts, rels_name)
    for rid in dropped_rids:
        rd = re.sub(rb'<Relationship\b[^>]*\bId="' + re.escape(rid.encode()) + rb'"[^>]*/>', b"", rd)
    if new_rels:
        rd = rd.replace(b"</Relationships>", b"".join(new_rels) + b"</Relationships>")
    rp = next(p for p in parts if p.name == rels_name)
    rp.data, rp.state = rd, "dirty"
    ct = _current(model, parts, CONTENT_TYPES)
    for dn in dropped:
        ct = re.sub(rb'<Override\b[^>]*PartName="/' + re.escape(dn.encode()) + rb'"[^>]*/>', b"", ct)
    if new_types:
        ct = ct.replace(b"</Types>", b"".join(new_types) + b"</Types>")
    cp = next(p for p in parts if p.name == CONTENT_TYPES)
    cp.data, cp.state = ct, "dirty"
    parts.extend(added)
