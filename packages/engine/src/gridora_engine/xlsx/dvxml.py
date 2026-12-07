"""Data validation (<dataValidations>) of a sheet: read it from the sheet's tail, build it back, patch it in (v0.15.0).

Only `list` rules are made by the app; every other kind is read into the same model and written back with the
attributes it came with (`editable` False), so a file's validation survives a round trip. The element sits after
<conditionalFormatting> and before <hyperlinks>, <printOptions>, <pageMargins> ... (the schema's order).
"""
from __future__ import annotations

import re
from xml.sax.saxutils import escape, quoteattr

from gridora_contracts.models import Range, Validation

from ..package import xmlsafe
from .cellparse import parse_ref
from .textenc import col_letters

_ELEMENT = re.compile(rb"<dataValidations\b[^>]*?/>|<dataValidations\b.*?</dataValidations>", re.DOTALL)
_NEXT = re.compile(
    rb"<(?:hyperlinks|printOptions|pageMargins|pageSetup|headerFooter|rowBreaks|colBreaks|customProperties|"
    rb"cellWatches|ignoredErrors|smartTags|drawing|legacyDrawing|legacyDrawingHF|drawingHF|picture|oleObjects|"
    rb"controls|webPublishItems|tableParts|extLst)\b"
)
MAX_VALIDATIONS = 2_000
MAX_LIST_CHARS = 255   # Excel's limit for an inline list


def _ranges(sqref: str, sheet_id: str) -> list[Range]:
    out: list[Range] = []
    for part in sqref.split():
        a, _, b = part.replace("$", "").partition(":")
        try:
            r0, c0 = parse_ref(a)
            r1, c1 = parse_ref(b or a)
        except (ValueError, OverflowError):
            continue
        out.append(Range(sheet_id=sheet_id, r0=min(r0, r1), c0=min(c0, c1), r1=max(r0, r1), c1=max(c0, c1)))
    return out


def _flag(v: str | None, default: bool) -> bool:
    return default if v is None else v in ("1", "true")


def read(tail: bytes, sheet_id: str) -> list[Validation]:
    """The validations in the bytes that follow </sheetData> (empty when there are none)."""
    m = _ELEMENT.search(tail)
    if not m or m.group(0).endswith(b"/>") and b"</" not in m.group(0):
        return []
    found: list[Validation] = []
    cur: dict[str, str] = {}
    text: list[str] = []
    field: list[str] = []

    def start(name: str, attrs: dict[str, str]) -> None:
        if name == "dataValidation":
            cur.clear()
            cur.update(attrs)
        elif name in ("formula1", "formula2"):
            field.append(name)
            text.clear()

    def chars(data: str) -> None:
        if field:
            text.append(data)

    def end(name: str) -> None:
        if name in ("formula1", "formula2") and field:
            cur[name] = "".join(text)
            field.clear()
        elif name == "dataValidation" and len(found) < MAX_VALIDATIONS:
            found.append(_one(cur, sheet_id))

    xmlsafe.parse(m.group(0), start=start, end=end, chars=chars, max_depth=8, namespaces=False)
    return [v for v in found if v.ranges]


def _one(a: dict[str, str], sheet_id: str) -> Validation:
    kind = a.get("type", "none")
    f1 = a.get("formula1")
    items = source = None
    if kind == "list" and f1 is not None:
        if f1.startswith('"') and f1.endswith('"') and len(f1) >= 2:
            items = [x for x in f1[1:-1].split(",")]
        else:
            source = f1
    ok_kind = kind in ("list", "whole", "decimal", "date", "time", "textLength", "custom")
    return Validation(
        ranges=_ranges(a.get("sqref", ""), sheet_id), kind=kind if ok_kind else "custom",
        items=items, source=source, operator=a.get("operator"),
        formula1=None if kind == "list" else f1, formula2=a.get("formula2"),
        allow_blank=_flag(a.get("allowBlank"), False), show_dropdown=not _flag(a.get("showDropDown"), False),
        show_error=_flag(a.get("showErrorMessage"), False), error_title=a.get("errorTitle"), error=a.get("error"),
        prompt_title=a.get("promptTitle"), prompt=a.get("prompt"),
        error_style=a.get("errorStyle", "stop") if a.get("errorStyle") in ("warning", "information") else "stop",
        editable=kind == "list",
    )


def _sqref(v: Validation) -> str:
    return " ".join(
        f"{col_letters(r.c0)}{r.r0 + 1}" + ("" if (r.r0, r.c0) == (r.r1, r.c1) else f":{col_letters(r.c1)}{r.r1 + 1}")
        for r in v.ranges
    )


def list_formula(v: Validation) -> str | None:
    if v.items is not None:
        return '"' + ",".join(v.items) + '"'
    return v.source


def xml_of(validations: list[Validation]) -> bytes:
    """The <dataValidations> element for these rules (b"" when there are none)."""
    if not validations:
        return b""
    parts: list[str] = []
    for v in validations:
        attrs = [f'type="{v.kind}"']
        if v.error_style != "stop":
            attrs.append(f'errorStyle="{v.error_style}"')
        if v.operator:
            attrs.append(f'operator="{escape(v.operator)}"')
        if v.allow_blank:
            attrs.append('allowBlank="1"')
        if not v.show_dropdown:
            attrs.append('showDropDown="1"')   # the file's flag is inverted: 1 HIDES the arrow
        if v.prompt:
            attrs.append('showInputMessage="1"')
        if v.show_error:
            attrs.append('showErrorMessage="1"')
        for key, val in (("errorTitle", v.error_title), ("error", v.error), ("promptTitle", v.prompt_title), ("prompt", v.prompt)):
            if val:
                attrs.append(f"{key}={quoteattr(val)}")
        attrs.append(f'sqref="{_sqref(v)}"')
        f1 = list_formula(v) if v.kind == "list" else v.formula1
        body = (f"<formula1>{escape(f1)}</formula1>" if f1 else "") + (f"<formula2>{escape(v.formula2)}</formula2>" if v.formula2 else "")
        parts.append(f"<dataValidation {' '.join(attrs)}>{body}</dataValidation>")
    return f'<dataValidations count="{len(validations)}">{"".join(parts)}</dataValidations>'.encode()


def patch(tail: bytes, element: bytes) -> bytes:
    """The bytes after </sheetData> with the validations replaced by `element` (b"" removes them)."""
    m = _ELEMENT.search(tail)
    if m:
        return tail[: m.start()] + element + tail[m.end():]
    if not element:
        return tail
    nxt = _NEXT.search(tail)
    if nxt:
        return tail[: nxt.start()] + element + tail[nxt.start():]
    end = tail.rfind(b"</worksheet>")
    return tail[:end] + element + tail[end:] if end >= 0 else tail + element
