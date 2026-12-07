"""Conditional formatting (<conditionalFormatting>) of a sheet and the <dxfs> of styles.xml (v0.16.0).

The app makes `cellIs`, `containsText`, `duplicateValues` and `uniqueValues` rules with a fill colour, a font colour
and bold. Every other rule (colour scales, data bars, formulas, top-10 ...) is read as an `other` rule that keeps its
<cfRule> text and is written back as it came. Rules are written one <conditionalFormatting> element each, priorities
renumbered in list order; looks the file already had keep their dxfId, new looks are appended to <dxfs>.
"""
from __future__ import annotations

import re
from xml.sax.saxutils import escape, quoteattr

from gridora_contracts.models import ConditionalFormat, Range

from ..errors import GridoraEngineError
from ..package import xmlsafe
from .cellparse import parse_ref
from .dvxml import _NEXT, _ranges
from .textenc import col_letters

_ELEMENT = re.compile(rb"<conditionalFormatting\b[^>]*?/>|<conditionalFormatting\b.*?</conditionalFormatting>", re.DOTALL)
_CFRULE = re.compile(rb"<cfRule\b[^>]*?/>|<cfRule\b.*?</cfRule>", re.DOTALL)
_DXFS = re.compile(rb"<dxfs\b[^>]*?/>|<dxfs\b[^>]*?>.*?</dxfs>", re.DOTALL)
_DXF = re.compile(rb"<dxf\b[^>]*?/>|<dxf\b[^>]*?>.*?</dxf>", re.DOTALL)
_DV = re.compile(rb"<dataValidations\b")
_STYLE_NEXT = re.compile(rb"<(?:tableStyles|colors|extLst)\b")
MAX_RULES = 2_000
OPERATORS = (
    "greaterThan", "lessThan", "between", "equal", "notEqual", "greaterThanOrEqual", "lessThanOrEqual", "notBetween",
)
TWO_VALUES = ("between", "notBetween")
_NUMBER = re.compile(r"^-?\d+(\.\d+)?([eE][+-]?\d+)?$")
_STRING = re.compile(r'^"([^"]|"")*"$')

Look = tuple[str | None, str | None, bool]   # fill, font colour, bold


# ---------------------------------------------------------------------------------------------- styles.xml <dxfs>
def _color(raw: bytes | None) -> str | None:
    if raw is None:
        return None
    m = re.search(rb'rgb="([0-9A-Fa-f]{6,8})"', raw)
    return "#" + m.group(1)[-6:].decode().upper() if m else None


def read_dxfs(styles: bytes) -> list[Look]:
    """The look of each <dxf> in styles.xml: fill, font colour, bold (what the grid can show)."""
    sec = _DXFS.search(styles)
    if sec is None:
        return []
    out: list[Look] = []
    for m in _DXF.finditer(sec.group(0)):
        raw = m.group(0)
        font = re.search(rb"<font\b.*?</font>", raw, re.DOTALL)
        fill = re.search(rb"<fill\b.*?</fill>", raw, re.DOTALL)
        fcol = re.search(rb"<color\b[^>]*>", font.group(0)) if font else None
        bold = bool(font and re.search(rb'<b(?:\s+val="(?:1|true)")?\s*/>', font.group(0)))
        bg = re.search(rb"<bgColor\b[^>]*>", fill.group(0)) if fill else None
        fg = re.search(rb"<fgColor\b[^>]*>", fill.group(0)) if fill else None
        out.append((_color(bg.group(0) if bg else None) or _color(fg.group(0) if fg else None),
                    _color(fcol.group(0) if fcol else None), bold))
    return out


def count_dxfs(styles: bytes) -> int:
    sec = _DXFS.search(styles)
    return len(_DXF.findall(sec.group(0))) if sec else 0


def dxf_xml(look: Look) -> bytes:
    fill, font, bold = look
    parts: list[str] = []
    if bold or font:
        parts.append("<font>" + ("<b/>" if bold else "") + (f'<color rgb="FF{font[1:]}"/>' if font else "") + "</font>")
    if fill:
        parts.append(f'<fill><patternFill patternType="solid"><fgColor rgb="FF{fill[1:]}"/><bgColor rgb="FF{fill[1:]}"/></patternFill></fill>')
    return ("<dxf>" + "".join(parts) + "</dxf>").encode()


def patch_dxfs(styles: bytes, added: list[bytes]) -> bytes:
    """styles.xml with `added` <dxf> entries appended to <dxfs> (the section is made when the file has none)."""
    if not added:
        return styles
    m = _DXFS.search(styles)
    if m is not None:
        raw = m.group(0)
        n = len(_DXF.findall(raw))
        if raw.endswith(b"/>") and b"</dxfs>" not in raw:
            new = b'<dxfs count="%d">' % (n + len(added)) + b"".join(added) + b"</dxfs>"
        else:
            head = re.match(rb"<dxfs\b[^>]*?>", raw)
            assert head
            ot = re.sub(rb'\scount="\d+"', b"", head.group(0))[:-1] + b' count="%d">' % (n + len(added))
            new = ot + raw[len(head.group(0)): raw.rindex(b"</dxfs>")] + b"".join(added) + b"</dxfs>"
        return styles[: m.start()] + new + styles[m.end():]
    new = b'<dxfs count="%d">' % len(added) + b"".join(added) + b"</dxfs>"
    cs = styles.find(b"</cellStyles>")
    if cs >= 0:
        at = cs + len(b"</cellStyles>")
    else:
        nxt = _STYLE_NEXT.search(styles)
        at = nxt.start() if nxt else styles.rindex(b"</styleSheet>")
    return styles[:at] + new + styles[at:]


# ------------------------------------------------------------------------------------------------- the sheet tail
def _simple(f: str | None) -> bool:
    return f is not None and bool(_NUMBER.match(f.strip()) or _STRING.match(f.strip()))


def read(tail: bytes, sheet_id: str, dxfs: list[Look]) -> list[ConditionalFormat]:
    """The rules in the bytes that follow </sheetData>, in priority order (empty when there are none)."""
    found: list[tuple[int, int, ConditionalFormat]] = []
    for block in _ELEMENT.finditer(tail):
        el = block.group(0)
        if el.endswith(b"/>") and b"</" not in el:
            continue
        head = re.match(rb"<conditionalFormatting\b[^>]*>", el)
        sq = re.search(rb'sqref="([^"]*)"', head.group(0)) if head else None
        ranges = _ranges(sq.group(1).decode("utf-8", "replace"), sheet_id) if sq else []
        if not ranges:
            continue
        for rule in _CFRULE.finditer(el):
            if len(found) >= MAX_RULES:
                break
            found.append((*_priority(rule.group(0), len(found)), _one(rule.group(0), ranges, dxfs)))
    found.sort(key=lambda x: (x[0], x[1]))
    return [x[2] for x in found]


def _priority(raw: bytes, order: int) -> tuple[int, int]:
    m = re.search(rb'\spriority="(\d+)"', raw)
    return (int(m.group(1)) if m else 1_000_000, order)


def _attrs_and_formulas(raw: bytes) -> tuple[dict[str, str], list[str]]:
    attrs: dict[str, str] = {}
    formulas: list[str] = []
    text: list[str] = []
    state = {"in": False}

    def start(name: str, a: dict[str, str]) -> None:
        if name == "cfRule" and not attrs:
            attrs.update(a)
        elif name == "formula" and not state["in"]:
            state["in"] = True
            text.clear()

    def chars(data: str) -> None:
        if state["in"]:
            text.append(data)

    def end(name: str) -> None:
        if name == "formula" and state["in"]:
            formulas.append("".join(text))
            state["in"] = False

    xmlsafe.parse(raw, start=start, end=end, chars=chars, max_depth=12, namespaces=False)
    return attrs, formulas


def _one(raw: bytes, ranges: list[Range], dxfs: list[Look]) -> ConditionalFormat:
    try:
        a, formulas = _attrs_and_formulas(raw)
    except GridoraEngineError:  # a rule we cannot read stays as it is
        return ConditionalFormat(ranges=ranges, kind="other", raw=raw.decode("utf-8", "replace"), editable=False)
    kind = a.get("type", "")
    dxf = int(a["dxfId"]) if a.get("dxfId", "").isdigit() else None
    fill, font, bold = dxfs[dxf] if dxf is not None and dxf < len(dxfs) else (None, None, False)
    base = {"ranges": ranges, "fill_color": fill, "font_color": font, "bold": bold, "dxf_id": dxf,
                "stop_if_true": a.get("stopIfTrue") in ("1", "true")}
    other = ConditionalFormat(ranges=ranges, kind="other", raw=raw.decode("utf-8", "replace"), editable=False,
                              fill_color=fill, font_color=font, bold=bold, dxf_id=dxf)
    if kind == "cellIs" and a.get("operator") in OPERATORS:
        two = a["operator"] in TWO_VALUES
        if len(formulas) == (2 if two else 1) and all(_simple(f) for f in formulas):
            return ConditionalFormat(kind="cellIs", operator=a["operator"], formula1=formulas[0].strip(),
                                     formula2=formulas[1].strip() if two else None, **base)
    elif kind == "containsText" and a.get("operator") == "containsText" and a.get("text"):
        return ConditionalFormat(kind="containsText", operator="containsText", text=a["text"], **base)
    elif kind in ("duplicateValues", "uniqueValues") and not formulas:
        return ConditionalFormat(kind=kind, **base)
    return other


def look_of(rule: ConditionalFormat) -> Look:
    return (rule.fill_color, rule.font_color, bool(rule.bold))


def new_looks(rules: list[ConditionalFormat]) -> list[Look]:
    """The looks made here (no dxfId yet), once each, in the order the rules come."""
    out: list[Look] = []
    for r in rules:
        if r.kind != "other" and r.dxf_id is None and look_of(r) != (None, None, False) and look_of(r) not in out:
            out.append(look_of(r))
    return out


def _sqref(ranges: list[Range]) -> str:
    return " ".join(
        f"{col_letters(r.c0)}{r.r0 + 1}" + ("" if (r.r0, r.c0) == (r.r1, r.c1) else f":{col_letters(r.c1)}{r.r1 + 1}")
        for r in ranges
    )


def _rule_xml(rule: ConditionalFormat, priority: int, dxf_id: int | None) -> str:
    if rule.kind == "other":
        raw = rule.raw or ""
        raw = re.sub(r'\spriority="\d+"', "", raw, count=1)
        return re.sub(r"<cfRule\b", f'<cfRule priority="{priority}"', raw, count=1)
    attrs = [f'type="{rule.kind}"']
    if dxf_id is not None:
        attrs.append(f'dxfId="{dxf_id}"')
    attrs.append(f'priority="{priority}"')
    if rule.stop_if_true:
        attrs.append('stopIfTrue="1"')
    body = ""
    if rule.kind == "cellIs":
        attrs.append(f'operator="{rule.operator}"')
        body = f"<formula>{escape(rule.formula1 or '0')}</formula>" + (f"<formula>{escape(rule.formula2)}</formula>" if rule.formula2 else "")
    elif rule.kind == "containsText":
        top = f"{col_letters(rule.ranges[0].c0)}{rule.ranges[0].r0 + 1}"
        attrs += ['operator="containsText"', f"text={quoteattr(rule.text or '')}"]
        quoted = (rule.text or "").replace('"', '""')
        body = f'<formula>{escape("NOT(ISERROR(SEARCH(" + chr(34) + quoted + chr(34) + "," + top + ")))")}</formula>'
    return f"<cfRule {' '.join(attrs)}>{body}</cfRule>" if body else f"<cfRule {' '.join(attrs)}/>"


def xml_of(rules: list[ConditionalFormat], base_dxf: int, looks: list[Look]) -> bytes:
    """The <conditionalFormatting> elements for these rules (b"" when there are none). `looks` are the new dxf entries
    (see `new_looks`), numbered from `base_dxf`."""
    out: list[str] = []
    for i, r in enumerate(rules, start=1):
        dxf = r.dxf_id
        if dxf is None and r.kind != "other" and look_of(r) != (None, None, False):
            dxf = base_dxf + looks.index(look_of(r))
        out.append(f'<conditionalFormatting sqref="{_sqref(r.ranges)}">{_rule_xml(r, i, dxf)}</conditionalFormatting>')
    return "".join(out).encode()


def patch(tail: bytes, element: bytes) -> bytes:
    """The bytes after </sheetData> with the conditional formats replaced by `element` (b"" removes them)."""
    blocks = list(_ELEMENT.finditer(tail))
    if blocks:
        first = blocks[0].start()
        out = bytearray()
        last = 0
        for b in blocks:
            out += tail[last: b.start()]
            last = b.end()
        out += tail[last:]
        return bytes(out[:first]) + element + bytes(out[first:])
    if not element:
        return tail
    dv = _DV.search(tail)
    nxt = _NEXT.search(tail)
    at = dv.start() if dv else nxt.start() if nxt else tail.rfind(b"</worksheet>")
    return tail[:at] + element + tail[at:] if at >= 0 else tail + element


__all__ = ["count_dxfs", "dxf_xml", "new_looks", "parse_ref", "patch", "patch_dxfs", "read", "read_dxfs", "xml_of"]
