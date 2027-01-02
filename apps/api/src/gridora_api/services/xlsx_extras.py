# ruff: noqa: E501  (long XML templates)
"""Things that live beside the sheet in Gridora (sparklines, shapes, pictures, text boxes) written into an
exported xlsx, so Excel shows them: sparklines as x14 sparkline groups, the rest as a drawing part.

Works on the finished file (zip surgery), because the engine does not know these objects. Anything that cannot be
written is left out and named in the returned notes."""

from __future__ import annotations

import base64
import io
import os
import re
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any
from xml.sax.saxutils import escape, quoteattr

from PIL import Image

EMU = 9525  # one pixel
MAX_PIXELS = 40_000_000  # a converted picture is decoded whole: no decompression bombs
NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
NS_CT = "http://schemas.openxmlformats.org/package/2006/content-types"
T_DRAWING = f"{NS_REL}/drawing"
T_IMAGE = f"{NS_REL}/image"
CT_DRAWING = "application/vnd.openxmlformats-officedocument.drawing+xml"
MARK = "<!--gridora-->"  # tells our own objects from the file's, so a re-export never doubles them
_OWN_SPARK = re.compile(
    r"<ext\b(?:(?!</ext>).)*?" + re.escape(MARK) + r"(?:(?!</ext>).)*?</ext>", re.S
)
_OWN_ANCHOR = re.compile(
    r"<xdr:oneCellAnchor\b(?:(?!</xdr:oneCellAnchor>).)*?name=\"Gridora [^\"]*\"(?:(?!</xdr:oneCellAnchor>).)*?</xdr:oneCellAnchor>",
    re.S,
)
SPARK_URI = "{05C60535-1F16-4fd2-B633-F4F36F0B64E0}"
_IMG = {"png": "png", "jpeg": "jpeg", "gif": "gif"}


@dataclass
class SheetExtras:
    name: str  # the sheet's name in the workbook
    sparklines: list[dict[str, Any]] = field(default_factory=list)
    shapes: list[dict[str, Any]] = field(default_factory=list)
    text_boxes: list[dict[str, Any]] = field(default_factory=list)


def col_letters(c: int) -> str:
    s = ""
    c += 1
    while c:
        c, rem = divmod(c - 1, 26)
        s = chr(65 + rem) + s
    return s


def _a1(r: int, c: int) -> str:
    return f"{col_letters(c)}{r + 1}"


def _quote_sheet(name: str) -> str:
    return "'" + name.replace("'", "''") + "'"


def sparkline_ext(items: list[dict[str, Any]], sheet_name: str) -> str:
    groups = []
    for s in items:
        kind = {"line": "", "column": ' type="column"', "winloss": ' type="stacked"'}[s["kind"]]
        rgb = "FF" + s["color"][1:].upper()
        ref = f"{_quote_sheet(sheet_name)}!{_a1(s['r0'], s['c0'])}:{_a1(s['r1'], s['c1'])}"
        groups.append(
            f'<x14:sparklineGroup{kind} displayEmptyCellsAs="gap">'
            f'<x14:colorSeries rgb="{rgb}"/><x14:colorNegative rgb="FFD00000"/>'
            f'<x14:colorAxis rgb="FF000000"/><x14:colorMarkers rgb="{rgb}"/>'
            f'<x14:colorFirst rgb="{rgb}"/><x14:colorLast rgb="{rgb}"/>'
            f'<x14:colorHigh rgb="{rgb}"/><x14:colorLow rgb="{rgb}"/>'
            f"<x14:sparklines><x14:sparkline><xm:f>{escape(ref)}</xm:f>"
            f"<xm:sqref>{_a1(s['r'], s['c'])}</xm:sqref></x14:sparkline></x14:sparklines>"
            "</x14:sparklineGroup>"
        )
    return (
        f'<ext xmlns:x14="http://schemas.microsoft.com/office/spreadsheetml/2009/9/main" uri="{SPARK_URI}">'
        '<x14:sparklineGroups xmlns:xm="http://schemas.microsoft.com/office/excel/2006/main">'
        + "".join(groups)
        + f"</x14:sparklineGroups>{MARK}</ext>"
    )


_XDR = 'xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'


def _anchor(s: dict[str, Any], body: str) -> str:
    return (
        f"<xdr:oneCellAnchor {_XDR}><xdr:from><xdr:col>{s['c']}</xdr:col><xdr:colOff>{max(0, s.get('dx', 0)) * EMU}</xdr:colOff>"
        f"<xdr:row>{s['r']}</xdr:row><xdr:rowOff>{max(0, s.get('dy', 0)) * EMU}</xdr:rowOff></xdr:from>"
        f'<xdr:ext cx="{s["w"] * EMU}" cy="{s["h"] * EMU}"/>{body}<xdr:clientData/></xdr:oneCellAnchor>'
    )


def _line(stroke: str, width: int, arrow: bool = False) -> str:
    tail = '<a:tailEnd type="triangle"/>' if arrow else ""
    return f'<a:ln w="{width * EMU}"><a:solidFill><a:srgbClr val="{stroke[1:].upper()}"/></a:solidFill>{tail}</a:ln>'


def _xfrm(s: dict[str, Any]) -> str:
    return f'<a:xfrm><a:off x="0" y="0"/><a:ext cx="{s["w"] * EMU}" cy="{s["h"] * EMU}"/></a:xfrm>'


def shape_anchor(s: dict[str, Any], n: int) -> str:
    name = quoteattr(f"Gridora shape {n}")
    if s["kind"] in ("rect", "ellipse"):
        fill = (
            "<a:noFill/>"
            if s["fill"] == "none"
            else f'<a:solidFill><a:srgbClr val="{s["fill"][1:].upper()}"/></a:solidFill>'
        )
        geom = "rect" if s["kind"] == "rect" else "ellipse"
        return _anchor(
            s,
            (
                f'<xdr:sp macro="" textlink=""><xdr:nvSpPr><xdr:cNvPr id="{n}" name={name}/><xdr:cNvSpPr/></xdr:nvSpPr>'
                f'<xdr:spPr>{_xfrm(s)}<a:prstGeom prst="{geom}"><a:avLst/></a:prstGeom>{fill}{_line(s["stroke"], s["width"])}</xdr:spPr></xdr:sp>'
            ),
        )
    return _anchor(
        s,
        (  # line, arrow
            f'<xdr:cxnSp macro=""><xdr:nvCxnSpPr><xdr:cNvPr id="{n}" name={name}/><xdr:cNvCxnSpPr/></xdr:nvCxnSpPr>'
            f'<xdr:spPr>{_xfrm(s)}<a:prstGeom prst="line"><a:avLst/></a:prstGeom>{_line(s["stroke"], s["width"], s["kind"] == "arrow")}</xdr:spPr></xdr:cxnSp>'
        ),
    )


def picture_anchor(s: dict[str, Any], n: int, rid: str) -> str:
    return _anchor(
        s,
        (
            f'<xdr:pic><xdr:nvPicPr><xdr:cNvPr id="{n}" name="Gridora picture {n}"/><xdr:cNvPicPr><a:picLocks noChangeAspect="1"/></xdr:cNvPicPr></xdr:nvPicPr>'
            f'<xdr:blipFill><a:blip xmlns:r="{NS_REL}" r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></xdr:blipFill>'
            f'<xdr:spPr>{_xfrm(s)}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></xdr:spPr></xdr:pic>'
        ),
    )


def text_box_anchor(t: dict[str, Any], n: int) -> str:
    sz = int(t["size"]) * 100
    b = ' b="1"' if t["bold"] else ""
    paras = "".join(
        f'<a:p><a:r><a:rPr lang="en-US" sz="{sz}"{b}><a:solidFill><a:srgbClr val="{t["color"][1:].upper()}"/></a:solidFill></a:rPr>'
        f"<a:t>{escape(line)}</a:t></a:r></a:p>"
        for line in (t["text"].split("\n") or [""])
    )
    return _anchor(
        t,
        (
            f'<xdr:sp macro="" textlink=""><xdr:nvSpPr><xdr:cNvPr id="{n}" name="Gridora text {n}"/><xdr:cNvSpPr txBox="1"/></xdr:nvSpPr>'
            f'<xdr:spPr>{_xfrm(t)}<a:prstGeom prst="rect"><a:avLst/></a:prstGeom><a:noFill/>'
            f'<a:ln w="9525"><a:solidFill><a:srgbClr val="BFBFBF"/></a:solidFill></a:ln></xdr:spPr>'
            f'<xdr:txBody><a:bodyPr wrap="square" rtlCol="0"/><a:lstStyle/>{paras}</xdr:txBody></xdr:sp>'
        ),
    )


class _Pkg:
    def __init__(self, zf: zipfile.ZipFile) -> None:
        self.parts: dict[str, bytes] = {i.filename: zf.read(i) for i in zf.infolist()}
        self.order = [i.filename for i in zf.infolist()]

    def text(self, name: str) -> str:
        return self.parts[name].decode("utf-8")

    def put(self, name: str, data: str | bytes) -> None:
        if name not in self.parts:
            self.order.append(name)
        self.parts[name] = data.encode("utf-8") if isinstance(data, str) else data


def _rels_name(part: str) -> str:
    p = PurePosixPath(part)
    return str(p.parent / "_rels" / (p.name + ".rels"))


def _resolve(base: str, target: str) -> str:
    if target.startswith("/"):
        return target[1:]
    return os.path.normpath(str(PurePosixPath(base).parent / target)).replace("\\", "/")


def _relationships(pkg: _Pkg, part: str) -> list[tuple[str, str, str]]:
    name = _rels_name(part)
    if name not in pkg.parts:
        return []
    return [
        (m.group(1), m.group(2), m.group(3))
        for m in re.finditer(
            r'<Relationship\b[^>]*?\bId="([^"]+)"[^>]*?\bType="([^"]+)"[^>]*?\bTarget="([^"]+)"',
            pkg.text(name),
        )
    ] + [
        (m.group(3), m.group(2), m.group(1))
        for m in re.finditer(
            r'<Relationship\b[^>]*?\bTarget="([^"]+)"[^>]*?\bType="([^"]+)"[^>]*?\bId="([^"]+)"',
            pkg.text(name),
        )
    ]


def _add_rel(pkg: _Pkg, part: str, rtype: str, target: str) -> str:
    name = _rels_name(part)
    xml = (
        pkg.text(name)
        if name in pkg.parts
        else f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="{NS_PKG_REL}"></Relationships>'
    )
    used = {int(m) for m in re.findall(r'Id="rId(\d+)"', xml)}
    rid = f"rId{max(used, default=0) + 1}"
    xml = xml.replace(
        "</Relationships>",
        f'<Relationship Id="{rid}" Type="{rtype}" Target="{escape(target)}"/></Relationships>',
    )
    pkg.put(name, xml)
    return rid


def _content_types(
    pkg: _Pkg, *, override: tuple[str, str] | None = None, default: tuple[str, str] | None = None
) -> None:
    ct = pkg.text("[Content_Types].xml")
    if default and f'Extension="{default[0]}"' not in ct:
        ct = re.sub(
            r"(<Types\b[^>]*>)",
            rf'\1<Default Extension="{default[0]}" ContentType="{default[1]}"/>',
            ct,
            count=1,
        )
    if override and f'PartName="/{override[0]}"' not in ct:
        ct = ct.replace(
            "</Types>", f'<Override PartName="/{override[0]}" ContentType="{override[1]}"/></Types>'
        )
    pkg.put("[Content_Types].xml", ct)


def _sheet_parts(pkg: _Pkg) -> dict[str, str]:
    wb = pkg.text("xl/workbook.xml")
    rels = {rid: target for rid, _t, target in _relationships(pkg, "xl/workbook.xml")}
    out: dict[str, str] = {}
    for m in re.finditer(r"<sheet\b([^>]*)/?>", wb):
        attrs = m.group(1)
        nm = re.search(r'\bname="([^"]*)"', attrs)
        rid = re.search(r'\br:id="([^"]*)"', attrs)
        if nm and rid and rid.group(1) in rels:
            name = (
                nm.group(1)
                .replace("&amp;", "&")
                .replace("&lt;", "<")
                .replace("&gt;", ">")
                .replace("&quot;", '"')
                .replace("&apos;", "'")
            )
            out[name] = _resolve("xl/workbook.xml", rels[rid.group(1)])
    return out


_AFTER_DRAWING = (
    "<legacyDrawing",
    "<legacyDrawingHF",
    "<picture",
    "<oleObjects",
    "<controls",
    "<webPublishItems",
    "<tableParts",
    "<extLst",
)


def _insert_before_any(xml: str, tags: tuple[str, ...], piece: str) -> str:
    pos = [i for t in tags if (i := xml.find(t)) != -1]
    at = min(pos) if pos else xml.rfind("</worksheet>")
    return xml[:at] + piece + xml[at:]


def _picture(data: str) -> tuple[str, bytes] | None:
    """(extension, bytes) for the file. Excel has no WebP, so that one becomes PNG."""
    m = re.match(r"^data:image/([a-z]+);base64,(.*)$", data, re.S)
    if not m:
        return None
    try:
        raw = base64.b64decode(m.group(2))
        if m.group(1) in _IMG:
            return _IMG[m.group(1)], raw
        if m.group(1) != "webp":
            return None
        with Image.open(io.BytesIO(raw), formats=["WEBP"]) as image:
            if image.width * image.height > MAX_PIXELS:
                return None
            out = io.BytesIO()
            image.convert("RGBA").save(out, "PNG")
        return "png", out.getvalue()
    except (ValueError, OSError):
        return None


def _patch_sheet(pkg: _Pkg, part: str, ex: SheetExtras, notes: list[str]) -> None:
    xml = _OWN_SPARK.sub("", pkg.text(part))
    xml = re.sub(r"<extLst>\s*</extLst>", "", xml)
    for _rid, rtype, target in _relationships(pkg, part):
        if rtype == T_DRAWING and _resolve(part, target) in pkg.parts:
            pkg.put(_resolve(part, target), _OWN_ANCHOR.sub("", pkg.text(_resolve(part, target))))
    if ex.sparklines:
        ext = sparkline_ext(ex.sparklines, ex.name)
        if "</extLst>" in xml:
            xml = xml.replace("</extLst>", ext + "</extLst>", 1)
        else:
            xml = xml.replace("</worksheet>", f"<extLst>{ext}</extLst></worksheet>", 1)
    anchors: list[str] = []
    media: list[tuple[dict[str, Any], str, bytes]] = []
    for s in ex.shapes:
        if s["kind"] == "picture":
            picture = _picture(s.get("data", ""))
            if picture is None:
                notes.append(f"{ex.name}: a picture could not be read and was left out")
                continue
            media.append((s, *picture))
    if not (ex.shapes or ex.text_boxes):
        pkg.put(part, xml)
        return
    drawing = None
    for _rid, rtype, target in _relationships(pkg, part):
        if rtype == T_DRAWING:
            drawing = _resolve(part, target)
    new_drawing = drawing is None
    if drawing is None:
        n = 1
        while f"xl/drawings/drawing{n}.xml" in pkg.parts:
            n += 1
        drawing = f"xl/drawings/drawing{n}.xml"
        pkg.put(
            drawing,
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><xdr:wsDr {_XDR}></xdr:wsDr>',
        )
        _content_types(pkg, override=(drawing, CT_DRAWING))
        rid = _add_rel(pkg, part, T_DRAWING, "../drawings/" + PurePosixPath(drawing).name)
        if "xmlns:r=" not in xml[: xml.find(">", xml.find("<worksheet")) + 1]:
            xml = xml.replace("<worksheet", f'<worksheet xmlns:r="{NS_REL}"', 1)
        xml = _insert_before_any(xml, _AFTER_DRAWING, f'<drawing r:id="{rid}"/>')
    dxml = pkg.text(drawing)
    base_id = 20000 + len(re.findall(r"<xdr:cNvPr\b", dxml))
    k = 0
    pics = {id(s): (ext, data) for s, ext, data in media}
    for s in ex.shapes:
        k += 1
        if s["kind"] == "picture":
            if id(s) not in pics:
                continue
            ext, data = pics[id(s)]
            i = 1
            while f"xl/media/gridora{i}.{ext}" in pkg.parts:
                i += 1
            mname = f"xl/media/gridora{i}.{ext}"
            pkg.put(mname, data)
            _content_types(pkg, default=(ext, f"image/{ext}"))
            rid = _add_rel(pkg, drawing, T_IMAGE, "../media/" + PurePosixPath(mname).name)
            anchors.append(picture_anchor(s, base_id + k, rid))
        else:
            anchors.append(shape_anchor(s, base_id + k))
    for t in ex.text_boxes:
        k += 1
        anchors.append(text_box_anchor(t, base_id + k))
    dxml = dxml.replace("</xdr:wsDr>", "".join(anchors) + "</xdr:wsDr>")
    pkg.put(drawing, dxml)
    pkg.put(part, xml)
    _ = new_drawing


_VIEW = re.compile(r"<sheetView\b[^>]*?(/?)>")


def right_to_left(xml: str) -> str:
    """The sheet's view set to right to left, as the app shows it (whatever the uploaded file said)."""

    def fix(m: re.Match[str]) -> str:
        tag = re.sub(r'\s+rightToLeft="[^"]*"', "", m.group(0))
        return tag.replace("<sheetView", '<sheetView rightToLeft="1"', 1)

    if _VIEW.search(xml):
        return _VIEW.sub(fix, xml)
    view = '<sheetViews><sheetView rightToLeft="1" workbookViewId="0"/></sheetViews>'
    return _insert_before_any(xml, ("<sheetFormatPr", "<cols", "<sheetData"), view)


def add_extras(path: str | os.PathLike[str], sheets: list[SheetExtras]) -> list[str]:
    """Write the extras into the xlsx at `path` (replaced atomically). Returns notes about what was left out."""
    notes: list[str] = []
    with zipfile.ZipFile(path) as zf:
        pkg = _Pkg(zf)
    parts = _sheet_parts(pkg)
    wanted = {s.name: s for s in sheets if s.sparklines or s.shapes or s.text_boxes}
    for name in wanted.keys() - parts.keys():
        notes.append(f"{name}: the sheet was not found in the file")
    for name, part in parts.items():
        if part not in pkg.parts:
            continue
        xml = pkg.text(part)
        turned = right_to_left(xml)
        if turned != xml:
            pkg.put(part, turned)
        if (
            name not in wanted
            and MARK not in pkg.text(part)
            and not any(
                t == T_DRAWING
                and "Gridora " in pkg.parts.get(_resolve(part, tg), b"").decode("utf-8", "ignore")
                for _r, t, tg in _relationships(pkg, part)
            )
        ):
            continue  # nothing of ours here, nothing to write
        _patch_sheet(pkg, part, wanted.get(name, SheetExtras(name)), notes)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.fspath(path)) or ".", suffix=".tmp")
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as out:
            for name in pkg.order:
                out.writestr(name, pkg.parts[name])
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise
    return notes
