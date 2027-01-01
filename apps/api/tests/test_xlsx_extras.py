"""Sparklines, shapes, pictures and text boxes are written into an exported xlsx."""

from __future__ import annotations

import base64
import io
import os
import re
import zipfile
from pathlib import Path

import pytest

from .conftest import Session
from .e2e_kit import Doc
from .helpers import wait_job
from .test_shapes import PNG

SPARK = {
    "id": "s1",
    "r": 0,
    "c": 5,
    "r0": 0,
    "c0": 0,
    "r1": 0,
    "c1": 3,
    "kind": "column",
    "color": "#ff0000",
}
SHAPES = [
    {"id": "a", "kind": "rect", "r": 2, "c": 1, "w": 120, "h": 80, "fill": "#ffeeaa"},
    {"id": "b", "kind": "arrow", "r": 3, "c": 3, "w": 100, "h": 40},
    {"id": "p", "kind": "picture", "r": 5, "c": 1, "w": 60, "h": 60, "data": PNG},
]
BOX = {"id": "t", "r": 8, "c": 2, "w": 200, "h": 60, "text": "سلام <x>\nline2", "bold": True}


def _export_xlsx(user: Session, d: Doc) -> zipfile.ZipFile:
    r = user.post(f"/api/v1/workbooks/{d.wb}/export", json={"format": "xlsx"})
    job = wait_job(user, r.json()["data"]["id"])
    assert job["status"] == "succeeded", job
    data = user.get(f"/api/v1/files/{job['result_ref']}/download").content
    if os.environ.get("GRIDORA_KEEP_XLSX"):
        open(os.environ["GRIDORA_KEEP_XLSX"], "wb").write(data)
    return zipfile.ZipFile(io.BytesIO(data))


def _put(user: Session, d: Doc) -> None:
    base = f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}"
    assert user.put(f"{base}/sparklines", json={"sparklines": [SPARK]}).status_code == 200
    assert user.put(f"{base}/shapes", json={"shapes": SHAPES}).status_code == 200
    assert user.put(f"{base}/text-boxes", json={"boxes": [BOX]}).status_code == 200


def test_the_objects_are_in_the_exported_file(user: Session, kind: str) -> None:
    if kind == "stub":
        pytest.skip("XLSX needs the real engine")
    d = Doc(user, kind)
    _put(user, d)
    z = _export_xlsx(user, d)
    names = z.namelist()
    sheet = next(n for n in names if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
    xml = z.read(sheet).decode()
    assert 'type="column"' in xml and "FFFF0000" in xml and "<xm:sqref>F1</xm:sqref>" in xml
    assert "<drawing " in xml
    drawing = next(n for n in names if n.startswith("xl/drawings/drawing") and n.endswith(".xml"))
    dx = z.read(drawing).decode()
    assert dx.count("<xdr:oneCellAnchor") == 4
    assert 'prst="ellipse"' not in dx and 'prst="rect"' in dx and "triangle" in dx
    assert "&lt;x&gt;" in dx and "xdr:pic" in dx
    assert any(n.startswith("xl/media/") for n in names)
    ct = z.read("[Content_Types].xml").decode()
    assert "drawing+xml" in ct and 'Extension="png"' in ct
    assert z.testzip() is None


def test_nothing_is_added_when_there_are_none(user: Session, kind: str) -> None:
    if kind == "stub":
        pytest.skip("XLSX needs the real engine")
    z = _export_xlsx(user, Doc(user, kind))
    assert not any(n.startswith("xl/drawings/") for n in z.namelist())


def test_writing_twice_never_doubles_the_objects(user: Session, kind: str, tmp_path: Path) -> None:
    if kind == "stub":
        pytest.skip("XLSX needs the real engine")
    from gridora_api.services.xlsx_extras import SheetExtras, add_extras

    d = Doc(user, kind)
    _put(user, d)
    z = _export_xlsx(user, d)
    z.close()
    path = tmp_path / "again.xlsx"

    r = user.post(f"/api/v1/workbooks/{d.wb}/export", json={"format": "xlsx"})
    job = wait_job(user, r.json()["data"]["id"])
    path.write_bytes(user.get(f"/api/v1/files/{job['result_ref']}/download").content)
    name = user.get(f"/api/v1/workbooks/{d.wb}").json()["data"]["sheets"][0]["name"]
    from gridora_api.api.v1.shapes import Shape
    from gridora_api.api.v1.text_boxes import TextBox

    full = [Shape.model_validate(x).model_dump() for x in SHAPES]
    extras = SheetExtras(name, [SPARK], full, [TextBox.model_validate(BOX).model_dump()])
    add_extras(path, [extras])
    add_extras(path, [extras])
    zz = zipfile.ZipFile(path)
    dx = zz.read(next(n for n in zz.namelist() if n.startswith("xl/drawings/drawing"))).decode()
    assert dx.count("<xdr:oneCellAnchor") == 4
    sheet = zz.read(
        next(n for n in zz.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
    ).decode()
    assert sheet.count("<x14:sparklineGroup ") == 1 and sheet.count("<drawing ") == 1
    add_extras(path, [SheetExtras(name)])  # none left: all of ours go
    zz = zipfile.ZipFile(path)
    assert (
        "x14:sparklineGroup"
        not in zz.read(
            next(n for n in zz.namelist() if re.match(r"xl/worksheets/sheet\d+\.xml$", n))
        ).decode()
    )


_DATA = "<sheetData/></worksheet>"
_PLAIN = '<worksheet><sheetViews><sheetView workbookViewId="0"/></sheetViews>' + _DATA
_LTR = (
    '<worksheet><sheetViews><sheetView rightToLeft="0" workbookViewId="0">'
    '<pane ySplit="1"/></sheetView></sheetViews>' + _DATA
)
_NO_VIEW = '<worksheet><sheetFormatPr defaultRowHeight="15"/>' + _DATA


@pytest.mark.parametrize("xml", [_PLAIN, _LTR, _NO_VIEW], ids=["plain", "ltr", "no-view"])
def test_every_exported_sheet_reads_right_to_left(xml: str) -> None:
    from gridora_api.services.xlsx_extras import right_to_left

    turned = right_to_left(xml)
    assert turned.count('<sheetView rightToLeft="1"') == 1 and turned.count("rightToLeft") == 1
    assert right_to_left(turned) == turned


def test_a_webp_picture_goes_into_the_file_as_png() -> None:
    from PIL import Image

    from gridora_api.services.xlsx_extras import _picture

    buffer = io.BytesIO()
    Image.new("RGB", (3, 2), "red").save(buffer, "WEBP")
    got = _picture("data:image/webp;base64," + base64.b64encode(buffer.getvalue()).decode())
    assert got is not None and got[0] == "png" and got[1].startswith(b"\x89PNG")
    assert _picture("data:image/webp;base64,AAAA") is None
