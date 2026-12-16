"""Pick-from-list rules on whole columns and rows, and the errors a bad list gives."""

from __future__ import annotations

from typing import Any

from .conftest import Session
from .e2e_kit import Doc

CSV = b"Name,Sex\nAli,\nSara,\n"
MAX_ROW = 1_048_575


def put(user: Session, d: Doc, range_: dict[str, int], items: list[str]) -> Any:
    rule = {
        "kind": "list",
        "items": items,
        "ranges": [{"sheet_id": d.sheet, **range_}],
        "allow_blank": True,
        "show_dropdown": True,
        "show_error": True,
        "error": None,
        "error_style": "stop",
        "editable": True,
    }
    return user.put(
        f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}/validations",
        json={"base_seq": 0, "range": {"sheet_id": d.sheet, **range_}, "validation": rule},
    )


def test_whole_column_list_covers_rows_added_later(user: Session, kind: str) -> None:
    d = Doc(user, kind, CSV)
    if kind == "stub":
        return
    r = put(user, d, {"r0": 0, "c0": 1, "r1": MAX_ROW, "c1": 1}, ["مرد", "زن"])
    assert r.status_code == 200, r.text
    rules = user.get(f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}/validations").json()["data"][
        "validations"
    ]
    assert rules[0]["items"] == ["مرد", "زن"]
    assert rules[0]["ranges"][0]["r1"] == MAX_ROW


def test_whole_row_list(user: Session, kind: str) -> None:
    d = Doc(user, kind, CSV)
    if kind == "stub":
        return
    r = put(user, d, {"r0": 1, "c0": 0, "r1": 1, "c1": 16_383}, ["yes", "no"])
    assert r.status_code == 200, r.text


def test_an_item_with_a_comma_is_refused_with_a_reason(user: Session, kind: str) -> None:
    d = Doc(user, kind, CSV)
    if kind == "stub":
        return
    r = put(user, d, {"r0": 1, "c0": 1, "r1": 2, "c1": 1}, ["مرد,زن"])
    assert r.status_code == 400
    assert r.json()["error"]["details"][0]["code"] == "validation.bad_items"


def _file_with_number_rule() -> bytes:
    """An xlsx whose B2:B4 only accept whole numbers (a rule the app cannot edit)."""
    import io
    import zipfile

    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pkg = "http://schemas.openxmlformats.org/package/2006/relationships"
    main = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    ct = "application/vnd.openxmlformats-officedocument.spreadsheetml"
    hdr = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    sheet = (
        f'{hdr}<worksheet xmlns="{main}"><dimension ref="A1:B4"/><sheetData>'
        '<row r="1"><c r="A1" t="inlineStr"><is><t>Name</t></is></c></row>'
        '<row r="2"><c r="B2"><v>1</v></c></row></sheetData>'
        '<dataValidations count="1"><dataValidation type="whole" operator="between" '
        'allowBlank="1" sqref="B2:B4"><formula1>0</formula1><formula2>9</formula2>'
        "</dataValidation></dataValidations></worksheet>"
    )
    parts = {
        "[Content_Types].xml": (
            f'{hdr}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" '
            'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            f'<Override PartName="/xl/workbook.xml" ContentType="{ct}.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" '
            f'ContentType="{ct}.worksheet+xml"/></Types>'
        ),
        "_rels/.rels": (
            f'{hdr}<Relationships xmlns="{pkg}"><Relationship Id="rId1" '
            f'Type="{rel}/officeDocument" Target="xl/workbook.xml"/></Relationships>'
        ),
        "xl/workbook.xml": (
            f'{hdr}<workbook xmlns="{main}" xmlns:r="{rel}"><sheets>'
            '<sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>'
        ),
        "xl/_rels/workbook.xml.rels": (
            f'{hdr}<Relationships xmlns="{pkg}"><Relationship Id="rId1" '
            f'Type="{rel}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>'
        ),
        "xl/worksheets/sheet1.xml": sheet,
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in parts.items():
            z.writestr(name, data)
    return buf.getvalue()


def test_a_list_replaces_the_number_rule_of_a_file_on_those_cells(user: Session, kind: str) -> None:
    if kind == "stub":
        return  # the stand-in engine does not read the rules of a file
    d = Doc(user, kind, _file_with_number_rule(), "v.xlsx")
    base = f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}/validations"
    before = user.get(base).json()["data"]["validations"]
    assert [v["kind"] for v in before] == ["whole"]
    r = put(user, d, {"r0": 2, "c0": 1, "r1": 3, "c1": 1}, ["مرد", "زن"])
    assert r.status_code == 200, r.text
    after = {v["kind"]: v["ranges"] for v in user.get(base).json()["data"]["validations"]}
    assert after["list"][0]["r0"] == 2 and after["list"][0]["r1"] == 3
    # the rest of the number rule (B2) is kept
    assert (after["whole"][0]["r0"], after["whole"][0]["r1"]) == (1, 1)
