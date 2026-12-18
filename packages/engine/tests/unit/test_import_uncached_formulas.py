"""Files from generators that save formulas without results (openpyxl, pandas) must open with the results computed."""
import zipfile

import pytest
from gridora_contracts import Window

from gridora_engine import create_engine

_CT = (
    '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
    '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
    "</Types>"
)
_NS = "http://schemas.openxmlformats.org/package/2006/relationships"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def _make(path, tail: str):
    rows = "".join(
        f'<row r="{i}"><c r="A{i}"><v>{i}</v></c><c r="D{i}"><f>A{i}*2</f>{tail}</c></row>' for i in range(1, 21)
    )
    parts = {
        "[Content_Types].xml": _CT,
        "_rels/.rels": f'<?xml version="1.0"?><Relationships xmlns="{_NS}"><Relationship Id="rId1" Type="{_REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'<?xml version="1.0"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="{_REL}"><sheets><sheet name="S" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": f'<?xml version="1.0"?><Relationships xmlns="{_NS}"><Relationship Id="rId1" Type="{_REL}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
        "xl/worksheets/sheet1.xml": f'<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{rows}</sheetData></worksheet>',
    }
    with zipfile.ZipFile(path, "w") as z:
        for k, v in parts.items():
            z.writestr(k, v)
    return path


@pytest.mark.parametrize("tail", ["<v></v>", "<v/>", "<v />"])
def test_formulas_saved_without_a_result_are_computed_on_import(tmp_path, tail):
    eng = create_engine({})
    h, wb, _ = eng.import_xlsx(_make(tmp_path / "n.xlsx", tail))
    w = eng.get_cells(h, wb.sheets[0].id, Window(row0=0, col0=0, rows=20, cols=5))
    got = {c.r: c.v.n for c in w.cells if c.c == 3}
    assert got == {i - 1: float(i * 2) for i in range(1, 21)}
