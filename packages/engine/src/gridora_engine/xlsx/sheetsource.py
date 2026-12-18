"""A worksheet part spooled to a private temp file, with a byte-scanned row index (hints).

Why: the decompressed sheet can be hundreds of MB; holding it in RAM per sheet does not scale,
and the exporter needs the original row bytes to patch only edited rows (DESIGN.md 5.3). The temp
file is created by tempfile.TemporaryFile (private, unlinked) and memory-mapped read-only.

The row index is a HINT built by a fast byte scan. Every parse of a row range still goes through
the safe expat path and is cross-checked against the index; any mismatch falls back to a full
safe parse (a crafted file may hide `<row ` in a comment or CDATA section).
"""
from __future__ import annotations

import mmap
import re
import tempfile
from array import array
from dataclasses import dataclass, field
from typing import IO, Any

from ..errors import import_failed, unsupported_workbook
from ..limits import Deadline, ResourceLimits
from ..package import xmlsafe
from ..package.xmlsafe import local
from ..package.zipin import SafeZip
from .cellparse import parse_ref

MAX_MERGES = 200_000  # more are still counted and kept in the file, but not listed

ROW_RE = re.compile(rb"<row\b([^>]*?)(/?)>")
R_ATTR = re.compile(rb'\br="(\d+)"')
SPANS_ATTR = re.compile(rb'\bspans="(\d+):(\d+)"')
CLOSE = b"</sheetData>"


@dataclass
class SheetFeatures:
    """Facts from everything outside <sheetData> (collected by a small, bounded parse)."""

    children: dict[str, int] = field(default_factory=dict)  # worksheet child -> count
    dimension: str = ""
    rtl: bool = False
    frozen_rows: int = 0
    frozen_cols: int = 0
    merge_cells: int = 0
    merges: list[tuple[int, int, int, int]] = field(default_factory=list)  # (r0, c0, r1, c1) of each <mergeCell>
    data_validations: int = 0
    conditional_formats: int = 0
    ext_uris: list[str] = field(default_factory=list)
    protected: bool = False
    views: int = 0
    autofilter: dict[str, object] | None = None  # {"ref", "locked", "cols": {colId: {"keys", "dates", "locked"}}}


class FeatureCollector:
    def __init__(self) -> None:
        self.f = SheetFeatures()
        self._depth = 0
        self._af: dict[str, Any] | None = None  # the <autoFilter> being read
        self._col: dict[str, Any] | None = None  # its current <filterColumn>

    def _merge(self, ref: str) -> None:
        if len(self.f.merges) >= MAX_MERGES:
            return
        a, _, b = ref.replace("$", "").partition(":")
        try:
            r0, c0 = parse_ref(a)
            r1, c1 = parse_ref(b or a)
        except (ValueError, OverflowError):
            return
        if (r0, c0) != (r1, c1):
            self.f.merges.append((min(r0, r1), min(c0, c1), max(r0, r1), max(c0, c1)))

    def start(self, name: str, attrs: dict[str, str]) -> None:
        ln = local(name)
        self._depth += 1
        f = self.f
        if self._depth == 2:
            f.children[ln] = f.children.get(ln, 0) + 1
            if ln == "dimension":
                f.dimension = attrs.get("ref", "")
            elif ln == "mergeCells":
                f.merge_cells += _int(attrs.get("count", "0"))
            elif ln == "dataValidations":
                f.data_validations += _int(attrs.get("count", "0"))
            elif ln == "conditionalFormatting":
                f.conditional_formats += 1
            elif ln == "sheetProtection":
                f.protected = attrs.get("sheet", "1") in ("1", "true")
            elif ln == "autoFilter" and f.autofilter is None:
                self._af = f.autofilter = {"ref": attrs.get("ref", ""), "locked": False, "cols": {}}
        elif self._depth == 3 and ln == "mergeCell":
            self._merge(attrs.get("ref", ""))
        elif self._af is not None:
            self._filter_part(ln, attrs)
        elif ln == "sheetView" and self._depth == 3:
            f.views += 1
            if f.views == 1:
                f.rtl = attrs.get("rightToLeft", "0") in ("1", "true")
        elif ln == "pane" and self._depth == 4 and attrs.get("state", "") in ("frozen", "frozenSplit"):
            f.frozen_cols = _int(attrs.get("xSplit", "0").split(".")[0])
            f.frozen_rows = _int(attrs.get("ySplit", "0").split(".")[0])
        elif ln == "ext" and self._depth == 3 and "uri" in attrs and len(f.ext_uris) < 50:
            f.ext_uris.append(attrs["uri"])

    def _filter_part(self, ln: str, attrs: dict[str, str]) -> None:
        """Inside <autoFilter>: value filters are kept, any other kind marks the filter as not editable here."""
        af, d = self._af, self._depth
        assert af is not None
        if d == 3 and ln == "filterColumn":
            self._col = {"keys": {}, "dates": [], "locked": False}
            af["cols"][_int(attrs.get("colId", "0"))] = self._col
        elif d == 3:
            af["locked"] = True  # a sort state or an extension inside the filter
        elif self._col is None:
            af["locked"] = True
        elif d == 4:
            if ln != "filters" or attrs.get("calendarType", "gregorian") not in ("", "gregorian"):
                self._col["locked"] = True  # custom, top 10, colour, icon or dynamic filter
            elif attrs.get("blank", "0") in ("1", "true"):
                self._col["keys"]["b"] = ""
        elif d == 5 and not self._col["locked"]:
            if ln == "filter" and "val" in attrs:
                v = attrs["val"]
                self._col["keys"]["b" if v == "" else "t:" + v.casefold()] = v
            elif ln == "dateGroupItem" and attrs.get("dateTimeGrouping") == "day":
                y, m, dd = (_int(attrs.get(k, "0")) for k in ("year", "month", "day"))
                self._col["dates"].append((y, m, dd))
            else:
                self._col["locked"] = True
        elif d > 5:
            self._col["locked"] = True

    def end(self, _name: str) -> None:
        if self._depth == 3:
            self._col = None
        elif self._depth == 2:
            self._af = None
        self._depth -= 1


def count_bytes(mm: mmap.mmap, pat: bytes) -> int:
    n = 0
    i = mm.find(pat)
    while i >= 0:
        n += 1
        i = mm.find(pat, i + len(pat))
    return n


def _int(s: str) -> int:
    try:
        return max(int(s), 0)
    except ValueError:
        return 0


_HT_ATTR = re.compile(rb'\sht="([^"]*)"')


class SheetSource:
    """Spooled, memory-mapped sheet bytes plus the row index."""

    def __init__(self, part_name: str, tmp: IO[bytes], mm: mmap.mmap | None, size: int) -> None:
        self.part_name = part_name
        self._tmp = tmp
        self.mm = mm
        self.size = size
        self.row_nums: array[int] = array("I")
        self.row_starts: array[int] = array("Q")
        self.sheetdata_start = 0  # offset of '<sheetData'
        self.data_start = 0
        self.data_end = 0  # offset of </sheetData> (or data_start when self-closing/empty)
        self.close_end = 0  # first byte after </sheetData>
        self.max_span_col = 0
        self.formula_count = 0
        self.noval_count = 0  # formulas saved without a result (files from generators such as openpyxl)
        self.hidden_rows: set[int] = set()  # rows with hidden="1" (SUBTOTAL 101-111 skips them)
        self.row_heights: dict[int, float] = {}  # rows with customHeight="1": their ht in points
        self.shared_count = 0
        self.array_count = 0
        self.metadata_count = 0
        self.features = SheetFeatures()
        self.indexed = False  # False: the byte scan could not be trusted -> eager full parse

    def row_end(self, i: int) -> int:
        return self.row_starts[i + 1] if i + 1 < len(self.row_starts) else self.data_end

    def slice(self, a: int, b: int) -> bytes:
        assert self.mm is not None
        return self.mm[a:b]

    def close(self) -> None:
        if self.mm is not None:
            self.mm.close()
            self.mm = None
        self._tmp.close()


def spool_and_scan(
    zin: SafeZip, part_name: str, limits: ResourceLimits, deadline: Deadline
) -> SheetSource:
    tmp = tempfile.TemporaryFile()  # noqa: SIM115 (owned by SheetSource.close)
    try:
        size = 0
        for chunk in zin.iter_chunks(part_name):
            tmp.write(chunk)
            size += len(chunk)
        tmp.flush()
        if size == 0:
            raise import_failed("xlsx.sheet_empty", "A worksheet part is empty.")
        mm = mmap.mmap(tmp.fileno(), 0, access=mmap.ACCESS_READ)
    except BaseException:
        tmp.close()
        raise
    src = SheetSource(part_name, tmp, mm, size)
    try:
        xmlsafe.check_encoding(bytes(mm[:600]))
        _scan(src, limits, deadline)
    except BaseException:
        src.close()
        raise
    return src


def _scan(src: SheetSource, limits: ResourceLimits, deadline: Deadline) -> None:
    mm = src.mm
    assert mm is not None
    i = mm.find(b"<sheetData")
    src.indexed = i >= 0
    if i >= 0:
        j = mm.find(b">", i)
        nxt = mm[i + 10 : i + 11]
        if j < 0 or nxt not in (b">", b" ", b"/", b"\n", b"\r", b"\t"):
            src.indexed = False
    if src.indexed:
        self_closing = mm[j - 1 : j] == b"/"
        src.sheetdata_start = i
        src.data_start = j + 1
        if self_closing:
            src.data_end = src.close_end = j + 1
        else:
            k = mm.rfind(CLOSE)
            if k < src.data_start:
                src.indexed = False
            else:
                src.data_end, src.close_end = k, k + len(CLOSE)
    if src.indexed:
        last = -1
        n = 0
        for m in ROW_RE.finditer(mm, src.data_start, src.data_end):
            ra = R_ATTR.search(m.group(1))
            r = int(ra.group(1)) - 1 if ra else last + 1
            if r <= last:
                src.indexed = False  # not ascending: do not trust the index
                break
            if r >= limits.max_rows:
                raise unsupported_workbook(
                    "sheet.dimension_exceeded", "A row lies outside the limits of a worksheet."
                )
            sp = SPANS_ATTR.search(m.group(1))
            if sp:
                src.max_span_col = max(src.max_span_col, int(sp.group(2)))
            attrs = m.group(1)
            if b"hidden=" in attrs and (b'hidden="1"' in attrs or b'hidden="true"' in attrs):
                src.hidden_rows.add(r)
            if b"customHeight=" in attrs and (b'customHeight="1"' in attrs or b'customHeight="true"' in attrs):
                ht = _HT_ATTR.search(attrs)
                if ht:
                    try:
                        src.row_heights[r] = float(ht.group(1))
                    except ValueError:
                        pass
            src.row_nums.append(r)
            src.row_starts.append(m.start())
            last = r
            n += 1
            if n & 0x3FFF == 0:
                deadline.check()
        if src.indexed and not n and src.data_end - src.data_start > 64:
            src.indexed = False  # data present but no rows found: odd markup (prefixes?)
    # cheap byte counts (approximate: they can over-count in crafted files)
    src.formula_count = count_bytes(mm, b"<f>") + count_bytes(mm, b"<f ")
    # openpyxl writes <f>..</f><v></v> (or <v />) for every formula: those need computing on import. (A formula
    # with no <v> element at all keeps reading as empty, as before: hand-made files look so, and tests rely on it.)
    src.noval_count = (
        sum(count_bytes(mm, tag) for tag in (b"</f><v/>", b"</f><v />", b"</f><v></v>"))
        if src.formula_count else 0
    )
    src.shared_count = count_bytes(mm, b't="shared"')
    src.array_count = count_bytes(mm, b't="array"')
    src.metadata_count = count_bytes(mm, b' cm="')
    collector = FeatureCollector()
    if src.indexed:
        frag = bytes(mm[: i]) + bytes(mm[src.close_end :])
        if len(frag) > limits.max_part_bytes:
            raise unsupported_workbook("zip.part_too_large", "A package entry is larger than allowed.")
        xmlsafe.parse(frag, start=collector.start, end=collector.end,
                      max_depth=limits.max_xml_depth, deadline=deadline)
        src.features = collector.f
