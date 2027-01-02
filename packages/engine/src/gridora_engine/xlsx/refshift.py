"""Move every coordinate an xlsx part holds when rows or columns are inserted or deleted.

The cells are moved by the cell store; this rewrites what points at them and is kept as XML: merged
ranges, conditional formats, drop-down rules, hyperlinks, selections and page breaks in the sheet;
comments (and their boxes), drawings, tables and pivot tables of the sheet; chart series, pivot sources
and defined names anywhere in the workbook. Only the elements concerned change, byte for byte.
"""
from __future__ import annotations

import html
import re
from collections.abc import Callable
from dataclasses import dataclass

from ..formula.structure import _shift_area, shift_formula, transform_index


@dataclass(frozen=True)
class Shift:
    axis: str  # "row" | "col"
    op: str  # "insert" | "delete"
    at: int
    count: int
    target: str  # name of the sheet whose rows / columns move

    def index(self, i: int) -> int | None:
        return transform_index(i, self.op, self.at, self.count)

    def clamp(self, i: int) -> int:
        """Where something anchored at line `i` goes: it does not vanish with a deleted line."""
        new = self.index(i)
        return self.at if new is None else new

    def area(self, ref: str) -> str | None:
        """A range or cell of the target sheet ("B2", "A1:C4", "C:D"); None when all of it is gone."""
        new, _lossy = _shift_area(ref, self.axis, self.op, self.at, self.count)
        return None if new == "#REF!" else new

    def sqref(self, refs: str) -> str | None:
        kept = [x for x in (self.area(p) for p in refs.split()) if x]
        return " ".join(kept) or None

    def formula(self, text: str, own: str) -> str:
        return shift_formula(text, own, self.target, self.axis, self.op, self.at, self.count)[0]


def _esc(text: str) -> bytes:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;").encode()


def _element(name: str) -> re.Pattern[bytes]:
    """A whole element, self-closing or with content, with any namespace prefix."""
    n = name.encode()
    return re.compile(
        rb"<((?:[\w-]+:)?" + n + rb")(?=[\s/>])((?:[^>\"']|\"[^\"]*\"|'[^']*')*?)(?:/>|>(.*?)</\1\s*>)", re.DOTALL
    )


def _attr(attrs: bytes, name: str) -> str | None:
    m = re.search(rb'(?:^|\s)' + name.encode() + rb'\s*=\s*"([^"]*)"', attrs)
    return html.unescape(m.group(1).decode("utf-8", "replace")) if m else None


def _set_attr(tag: bytes, name: str, value: str) -> bytes:
    pattern = re.compile(rb'(\s' + name.encode() + rb'\s*=\s*")[^"]*(")')
    return pattern.sub(lambda m: m.group(1) + _esc(value) + m.group(2), tag, count=1)


def _edit(data: bytes, name: str, change: Callable[[bytes, bytes | None, bytes], bytes]) -> bytes:
    """Replace every <name> element by `change(attributes, content, whole)`."""
    return _element(name).sub(lambda m: change(m.group(2), m.group(3), m.group(0)), data)


def _ref_attr(data: bytes, name: str, attr: str, fn: Callable[[str], str | None]) -> bytes:
    """Rewrite a reference attribute; the element goes when nothing is left of it."""

    def change(attrs: bytes, _content: bytes | None, whole: bytes) -> bytes:
        old = _attr(attrs, attr)
        if old is None:
            return whole
        new = fn(old)
        if new is None:
            return b""
        return whole if new == old else _set_attr(whole, attr, new)

    return _edit(data, name, change)


def _formulas(data: bytes, names: tuple[str, ...], shift: Shift, own: str) -> bytes:
    for name in names:
        def change(_attrs: bytes, content: bytes | None, whole: bytes) -> bytes:
            if not content or b"<" in content:
                return whole
            text = html.unescape(content.decode("utf-8", "replace"))
            new = shift.formula(text, own)
            if new == text:
                return whole
            start = whole.index(b">") + 1
            return whole[:start] + _esc(new) + whole[whole.rindex(b"</"):]

        data = _edit(data, name, change)
    return data


def _recount(data: bytes, container: str, child: str) -> bytes:
    """Fix count="..." and drop a container that lost all its children."""

    def change(attrs: bytes, content: bytes | None, whole: bytes) -> bytes:
        n = len(_element(child).findall(content or b""))
        if n == 0:
            return b""
        return _set_attr(whole[: whole.index(b">") + 1], "count", str(n)) + whole[whole.index(b">") + 1 :]

    return _edit(data, container, change)


def sheet_xml(data: bytes, shift: Shift, own: str) -> bytes:
    """A worksheet's XML around its <sheetData> (either side of it). `own` is this sheet's name."""
    formulas = ("formula", "formula1", "formula2", "f")
    if own.casefold() != shift.target.casefold():  # only what points into the moved sheet
        return _formulas(data, formulas, shift, own)
    data = _formulas(data, formulas, shift, own)
    data = _ref_attr(data, "mergeCell", "ref", lambda r: _merge(shift, r))
    data = _recount(data, "mergeCells", "mergeCell")
    data = _ref_attr(data, "conditionalFormatting", "sqref", shift.sqref)
    data = _ref_attr(data, "dataValidation", "sqref", shift.sqref)
    data = _recount(data, "dataValidations", "dataValidation")
    for name in ("hyperlink", "protectedRange", "ignoredError"):
        attr = "ref" if name == "hyperlink" else "sqref"
        data = _ref_attr(data, name, attr, shift.sqref)
        data = _recount(data, name + "s", name)

    def sqref_content(_a: bytes, content: bytes | None, whole: bytes) -> bytes:  # x14 rules
        new = shift.sqref((content or b"").decode())
        start = whole.index(b">") + 1
        return whole[:start] + (new or "#REF!").encode() + whole[whole.rindex(b"</"):]

    data = _edit(data, "sqref", sqref_content)
    for name, attr in (("selection", "activeCell"), ("selection", "sqref"), ("pane", "topLeftCell"),
                       ("sheetView", "topLeftCell")):
        data = _selection(data, name, attr, lambda ref: shift.sqref(ref) or "A1")
    brk = "rowBreaks" if shift.axis == "row" else "colBreaks"

    def breaks(_attrs: bytes, content: bytes | None, whole: bytes) -> bytes:
        def one(attrs: bytes, _c: bytes | None, item: bytes) -> bytes:
            i = _attr(attrs, "id")
            return item if i is None else _set_attr(item, "id", str(shift.clamp(int(i))))

        return _edit(whole, "brk", one)

    return _edit(data, brk, breaks)


def _selection(data: bytes, name: str, attr: str, fn: Callable[[str], str]) -> bytes:
    """Like `_ref_attr`, but only the start tag is touched (these elements hold other elements)."""
    n = name.encode()

    def change(m: re.Match[bytes]) -> bytes:
        tag = m.group(0)
        old = _attr(tag, attr)
        return tag if old is None else _set_attr(tag, attr, fn(old))

    return re.sub(rb"<(?:[\w-]+:)?" + n + rb"(?=[\s/>])[^>]*>", change, data)


def _merge(shift: Shift, ref: str) -> str | None:
    new = shift.area(ref)
    if new is None:
        return None
    a, _, b = new.partition(":")
    return None if not b or a == b else new  # one cell left: no merge


# -- parts beside the sheet ------------------------------------------------------------------------------
def comments(data: bytes, shift: Shift) -> bytes:
    """Old notes and threaded comments: they go with their cell."""
    for name in ("comment", "threadedComment"):
        data = _ref_attr(data, name, "ref", shift.area)
    return data


_ANCHOR = re.compile(rb"(<(?:[\w-]+:)?Anchor>)([^<]*)(</(?:[\w-]+:)?Anchor>)")
_SHAPE = re.compile(rb"<v:shape(?=[\s>])(?:(?!</v:shape>).)*</v:shape>", re.DOTALL)
_VML_ROW = re.compile(rb"(<x:Row>)\s*(\d+)\s*(</x:Row>)")
_VML_COL = re.compile(rb"(<x:Column>)\s*(\d+)\s*(</x:Column>)")


def vml(data: bytes, shift: Shift) -> bytes:
    """The boxes of old notes (and legacy controls)."""
    row = shift.axis == "row"

    def shape(m: re.Match[bytes]) -> bytes:
        s = m.group(0)
        pos = (_VML_ROW if row else _VML_COL).search(s)
        if pos is not None and b'ObjectType="Note"' in s and shift.index(int(pos.group(2))) is None:
            return b""  # the note's cell is gone, and the note with it
        s = (_VML_ROW if row else _VML_COL).sub(
            lambda v: v.group(1) + str(shift.clamp(int(v.group(2)))).encode() + v.group(3), s)

        def anchor(a: re.Match[bytes]) -> bytes:
            nums = [x.strip() for x in a.group(2).split(b",")]
            if len(nums) != 8:
                return a.group(0)
            for i in ((2, 6) if row else (0, 4)):
                nums[i] = str(shift.clamp(int(nums[i]))).encode()
            return a.group(1) + b", ".join(nums) + a.group(3)

        return _ANCHOR.sub(anchor, s)

    return _SHAPE.sub(shape, data)


def drawing(data: bytes, shift: Shift) -> bytes:
    """Pictures, shapes and chart frames follow the cells they are anchored to."""
    tag = "row" if shift.axis == "row" else "col"
    for end in ("from", "to"):
        def change(_attrs: bytes, content: bytes | None, whole: bytes) -> bytes:
            return re.sub(
                rb"(<(?:[\w-]+:)?" + tag.encode() + rb">)(\d+)(<)",
                lambda m: m.group(1) + str(shift.clamp(int(m.group(2)))).encode() + m.group(3),
                whole,
            )

        data = _edit(data, end, change)
    return data


def chart(data: bytes, shift: Shift) -> bytes:
    """Series, category and title references (always written with their sheet)."""
    return _formulas(data, ("f",), shift, "\0")


def pivot_table(data: bytes, shift: Shift) -> bytes:
    """Where the pivot table sits (on the moved sheet)."""
    return _selection(data, "location", "ref", lambda r: shift.area(r) or r)


def pivot_cache(data: bytes, shift: Shift) -> bytes:
    """The source range of a pivot table; a changed cache is re-read when the file is opened."""
    changed = False

    def change(m: re.Match[bytes]) -> bytes:
        nonlocal changed
        tag = m.group(0)
        sheet, ref = _attr(tag, "sheet"), _attr(tag, "ref")
        if ref is None or sheet is None or sheet.casefold() != shift.target.casefold():
            return tag
        new = shift.area(ref) or ref
        if new == ref:
            return tag
        changed = True
        return _set_attr(tag, "ref", new)

    data = re.sub(rb"<(?:[\w-]+:)?worksheetSource(?=[\s/>])[^>]*>", change, data)
    if changed and b"refreshOnLoad=" not in data:
        data = re.sub(rb"<((?:[\w-]+:)?pivotCacheDefinition)(?=[\s>])", rb'<\1 refreshOnLoad="1"', data, count=1)
    return data


def defined_names(data: bytes, shift: Shift) -> bytes:
    return _formulas(data, ("definedName",), shift, "\0")


# -- tables ----------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class TableChange:
    data: bytes | None  # None: the whole table was deleted
    new_headers: list[tuple[int, int, str]]  # (row, col, text) cells to write for inserted table columns


_REF = re.compile(r"^([A-Z]+)(\d+):([A-Z]+)(\d+)$")


def table(data: bytes, shift: Shift) -> TableChange:
    head = re.search(rb"<(?:[\w-]+:)?table(?=[\s>])[^>]*>", data)
    ref = _attr(head.group(0), "ref") if head else None
    m = _REF.match(ref or "")
    if head is None or ref is None or m is None:
        return TableChange(data, [])
    r0 = int(m.group(2)) - 1
    c0, c1 = _col(m.group(1)), _col(m.group(3))
    new_ref = shift.area(ref)
    if new_ref is None:
        return TableChange(None, [])
    header_rows = int(_attr(head.group(0), "headerRowCount") or "1")
    headers: list[tuple[int, int, str]] = []
    if shift.axis == "row" and shift.op == "delete" and header_rows and shift.index(r0) is None:
        tag = head.group(0)
        tag = (_set_attr(tag, "headerRowCount", "0") if b"headerRowCount=" in tag
               else tag[:-1] + b' headerRowCount="0">')
        data = data.replace(head.group(0), tag, 1)
        data = _element("autoFilter").sub(b"", data)
    data = data.replace(_first_tag(data, "table"), _set_attr(_first_tag(data, "table"), "ref", new_ref), 1)
    for name in ("autoFilter", "sortState", "sortCondition"):
        data = _selection(data, name, "ref", lambda r: shift.area(r) or r)
    data = _formulas(data, ("calculatedColumnFormula", "totalsRowFormula"), shift, shift.target)
    if shift.axis == "col":
        columns = [x.group(0) for x in _element("tableColumn").finditer(data)]
        block = re.search(rb"(<(?:[\w-]+:)?tableColumns\b[^>]*>)(.*?)(</(?:[\w-]+:)?tableColumns>)", data, re.DOTALL)
        if block is not None and len(columns) == c1 - c0 + 1:
            if shift.op == "delete":
                columns = [x for i, x in enumerate(columns) if shift.index(c0 + i) is not None]
            elif c0 < shift.at <= c1:
                used = {(_attr(x, "name") or "").casefold() for x in columns}
                ids = [int(_attr(x, "id") or "0") for x in columns]
                added: list[bytes] = []
                n, next_id = 1, max(ids, default=0) + 1
                for k in range(shift.count):
                    while f"column{n}" in used:
                        n += 1
                    title = f"Column{n}"
                    used.add(title.casefold())
                    added.append(b'<tableColumn id="%d" name="%s"/>' % (next_id + k, title.encode()))
                    if header_rows:
                        headers.append((r0, shift.at + k, title))
                columns[shift.at - c0 : shift.at - c0] = added
            opening = _set_attr(block.group(1), "count", str(len(columns)))
            data = data[: block.start()] + opening + b"".join(columns) + block.group(3) + data[block.end():]
    return TableChange(data, headers)


def _first_tag(data: bytes, name: str) -> bytes:
    m = re.search(rb"<(?:[\w-]+:)?" + name.encode() + rb"(?=[\s>])[^>]*>", data)
    return m.group(0) if m else b""


def _col(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1

