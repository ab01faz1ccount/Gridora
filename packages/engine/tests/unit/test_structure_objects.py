"""Inserting and deleting rows / columns: everything that sits on the cells moves with them."""
from __future__ import annotations

import pytest
from support import HDR, NS, PKG_REL, R, read_parts, sheet_doc, write_zip, xlsx_parts
from test_structure import shift

from gridora_engine import create_engine

XDR = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"

ROWS = "".join(
    f'<row r="{r}"><c r="A{r}"><v>{r}</v></c><c r="B{r}"><v>{r * 10}</v></c></row>' for r in range(1, 11)
)
AFTER = (
    '<mergeCells count="2"><mergeCell ref="C3:D4"/><mergeCell ref="A9:B9"/></mergeCells>'
    '<conditionalFormatting sqref="A2:A8"><cfRule type="expression" dxfId="0" priority="1"><formula>$B2&gt;$B$8</formula>'
    "</cfRule></conditionalFormatting>"
    '<dataValidations count="1"><dataValidation type="list" sqref="E5:E6"><formula1>$A$3:$A$5</formula1>'
    "</dataValidation></dataValidations>"
    '<hyperlinks><hyperlink ref="B7" location="Sheet1!A1"/></hyperlinks>'
    '<drawing r:id="rId1"/><legacyDrawing r:id="rId3"/><tableParts count="1"><tablePart r:id="rId4"/></tableParts>'
)


def rich(tmp_path):
    parts = xlsx_parts()
    parts["xl/worksheets/sheet1.xml"] = sheet_doc(ROWS, AFTER)
    parts["xl/worksheets/sheet2.xml"] = sheet_doc(
        '<row r="1"><c r="A1"><v>1</v></c></row>',
        '<dataValidations count="1"><dataValidation type="list" sqref="A1"><formula1>Sheet1!$A$3:$A$5</formula1>'
        "</dataValidation></dataValidations>")
    parts["xl/workbook.xml"] = parts["xl/workbook.xml"].replace(
        "</sheets>", '</sheets><definedNames><definedName name="pick">Sheet1!$A$3:$A$5</definedName></definedNames>')
    parts["xl/worksheets/_rels/sheet1.xml.rels"] = HDR + f'<Relationships xmlns="{PKG_REL}">' + "".join(
        f'<Relationship Id="rId{i}" Type="{R}/{kind}" Target="../{target}"/>' for i, kind, target in [
            (1, "drawing", "drawings/drawing1.xml"), (2, "comments", "comments1.xml"),
            (3, "vmlDrawing", "drawings/vmlDrawing1.vml"), (4, "table", "tables/table1.xml"),
        ]) + "</Relationships>"
    parts["xl/drawings/drawing1.xml"] = HDR + (
        f'<xdr:wsDr xmlns:xdr="{XDR}"><xdr:twoCellAnchor><xdr:from><xdr:col>4</xdr:col><xdr:colOff>0</xdr:colOff>'
        "<xdr:row>6</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from><xdr:to><xdr:col>6</xdr:col><xdr:colOff>0</xdr:colOff>"
        "<xdr:row>9</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to><xdr:clientData/></xdr:twoCellAnchor></xdr:wsDr>")
    parts["xl/comments1.xml"] = HDR + (
        f'<comments {NS}><authors><author>a</author></authors><commentList><comment ref="B6" authorId="0">'
        "<text><t>note</t></text></comment></commentList></comments>")
    parts["xl/drawings/vmlDrawing1.vml"] = (
        '<xml xmlns:v="urn:schemas-microsoft-com:vml" xmlns:x="urn:schemas-microsoft-com:office:excel">'
        '<v:shape id="s1"><x:ClientData ObjectType="Note"><x:Anchor>2, 0, 4, 0, 4, 0, 8, 0</x:Anchor>'
        "<x:Row>5</x:Row><x:Column>1</x:Column></x:ClientData></v:shape></xml>")
    parts["xl/tables/table1.xml"] = HDR + (
        f'<table {NS} id="1" name="T" displayName="T" ref="A1:B6"><autoFilter ref="A1:B6"/>'
        '<tableColumns count="2"><tableColumn id="1" name="1"/><tableColumn id="2" name="10"/></tableColumns></table>')
    parts["xl/charts/chart1.xml"] = HDR + (
        '<c:chartSpace xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart"><c:f>Sheet1!$B$2:$B$8</c:f></c:chartSpace>')
    ct = "application/vnd.openxmlformats-officedocument."
    parts["[Content_Types].xml"] = parts["[Content_Types].xml"].replace(
        "</Types>",
        '<Default Extension="vml" ContentType="application/vnd.openxmlformats-officedocument.vmlDrawing"/>'
        f'<Override PartName="/xl/drawings/drawing1.xml" ContentType="{ct}drawing+xml"/>'
        f'<Override PartName="/xl/comments1.xml" ContentType="{ct}spreadsheetml.comments+xml"/>'
        f'<Override PartName="/xl/tables/table1.xml" ContentType="{ct}spreadsheetml.table+xml"/>'
        f'<Override PartName="/xl/charts/chart1.xml" ContentType="{ct}drawingml.chart+xml"/></Types>')
    eng = create_engine({})
    h, wb, _ = eng.import_xlsx(write_zip(tmp_path / "rich.xlsx", parts))
    return eng, h, wb.sheets[0], wb.sheets[1]


def exported(eng, h, tmp_path, name="out.xlsx"):
    out = tmp_path / name
    eng.export_xlsx(h, out)
    eng.import_xlsx(out)  # still a file our reader accepts
    return {k: v.decode("utf-8") for k, v in read_parts(out).items() if k.endswith((".xml", ".vml"))}


def test_inserting_rows_moves_everything(tmp_path):
    eng, h, s, _other = rich(tmp_path)
    shift(eng, h, s.id, "row", "insert", 2, 2)
    p = exported(eng, h, tmp_path)
    sheet = p["xl/worksheets/sheet1.xml"]
    assert 'ref="C5:D6"' in sheet and 'ref="A11:B11"' in sheet
    assert 'sqref="A2:A10"' in sheet and "$B2&gt;$B$10" in sheet
    assert 'sqref="E7:E8"' in sheet and "$A$5:$A$7" in sheet
    assert 'ref="B9"' in sheet
    assert "<xdr:row>8</xdr:row>" in p["xl/drawings/drawing1.xml"] and "<xdr:row>11</xdr:row>" in p["xl/drawings/drawing1.xml"]
    assert 'ref="B8"' in p["xl/comments1.xml"]
    assert "<x:Row>7</x:Row>" in p["xl/drawings/vmlDrawing1.vml"]
    assert 'ref="A1:B8"' in p["xl/tables/table1.xml"]
    assert "Sheet1!$B$2:$B$10" in p["xl/charts/chart1.xml"]
    assert "Sheet1!$A$5:$A$7" in p["xl/workbook.xml"]
    assert "Sheet1!$A$5:$A$7" in p["xl/worksheets/sheet2.xml"]  # a rule of another sheet points here
    assert [(m.r0, m.r1) for m in eng.get_merges(h, s.id)] == [(4, 5), (10, 10)]


def test_deleting_rows_and_undo_is_exact(tmp_path):
    eng, h, s, other = rich(tmp_path)
    before = exported(eng, h, tmp_path, "before.xlsx")
    merges = eng.get_merges(h, s.id)
    rules = eng.get_validations(h, s.id)
    delta = shift(eng, h, s.id, "row", "delete", 2, 4)  # rows 3..6: a merge, the drop-down, its list, the note
    p = exported(eng, h, tmp_path, "cut.xlsx")
    sheet = p["xl/worksheets/sheet1.xml"]
    assert 'ref="C3' not in sheet and 'ref="A5:B5"' in sheet
    assert "<dataValidations" not in sheet
    assert "<comment " not in p["xl/comments1.xml"] and "<v:shape" not in p["xl/drawings/vmlDrawing1.vml"]
    assert "Sheet1!$B$2:$B$4" in p["xl/charts/chart1.xml"]
    eng.apply_delta(h, delta, inverse=True)
    assert eng.get_merges(h, s.id) == merges
    assert eng.get_validations(h, s.id) == rules
    after = exported(eng, h, tmp_path, "after.xlsx")
    for name in ("xl/comments1.xml", "xl/drawings/vmlDrawing1.vml", "xl/drawings/drawing1.xml",
                 "xl/tables/table1.xml", "xl/charts/chart1.xml"):
        assert after[name] == before[name], name
    assert "Sheet1!$A$3:$A$5" in after["xl/workbook.xml"]
    assert "Sheet1!$A$3:$A$5" in after["xl/worksheets/sheet2.xml"]
    sheet = after["xl/worksheets/sheet1.xml"]
    assert 'ref="C3:D4"' in sheet and 'sqref="E5:E6"' in sheet and 'ref="B7"' in sheet
    eng.apply_delta(h, delta, inverse=False)
    assert exported(eng, h, tmp_path, "redo.xlsx")["xl/charts/chart1.xml"] == p["xl/charts/chart1.xml"]
    assert other is not None


def test_inserting_a_column_inside_a_table_adds_a_named_column(tmp_path):
    eng, h, s, _other = rich(tmp_path)
    delta = shift(eng, h, s.id, "col", "insert", 1, 1)
    p = exported(eng, h, tmp_path)
    table = p["xl/tables/table1.xml"]
    assert 'ref="A1:C6"' in table and 'count="3"' in table and 'name="Column1"' in table
    assert "Column1" in p["xl/worksheets/sheet1.xml"]  # the header cell Excel needs
    assert 'ref="D3:E4"' in p["xl/worksheets/sheet1.xml"]
    eng.apply_delta(h, delta, inverse=True)
    assert 'ref="A1:B6"' in exported(eng, h, tmp_path, "u.xlsx")["xl/tables/table1.xml"]


def test_array_formulas_stay_arrays_after_a_move(tmp_path):
    from support import make_xlsx

    eng = create_engine({})
    rows = '<row r="1"><c r="A1"><v>2</v></c><c r="C1"><f t="array" ref="C1:C2">A1:A2*2</f><v>4</v></c></row><row r="2"><c r="A2"><v>3</v></c><c r="C2"><v>6</v></c></row>'
    h, wb, _ = eng.import_xlsx(make_xlsx(tmp_path / "a.xlsx", sheet_doc(rows)))
    shift(eng, h, wb.sheets[0].id, "row", "insert", 0, 1)
    assert 't="array" ref="C2:C3"' in exported(eng, h, tmp_path)["xl/worksheets/sheet1.xml"]


def test_only_a_filter_stands_in_the_way(tmp_path):
    from gridora_engine.errors import GridoraEngineError

    parts = xlsx_parts()
    parts["xl/worksheets/sheet1.xml"] = sheet_doc(ROWS, '<autoFilter ref="A1:B10"/>')
    eng = create_engine({})
    h, wb, _ = eng.import_xlsx(write_zip(tmp_path / "f.xlsx", parts))
    with pytest.raises(GridoraEngineError) as e:
        shift(eng, h, wb.sheets[0].id, "row", "insert", 0, 1)
    assert e.value.reason == "structure.filter_active"


def test_undo_out_of_order_writes_the_restored_rules(tmp_path):
    eng, h, s, _other = rich(tmp_path)
    first = shift(eng, h, s.id, "row", "delete", 2, 4)
    shift(eng, h, s.id, "row", "insert", 20, 1)  # the deletion is no longer the last change
    eng.apply_delta(h, first, inverse=True)
    sheet = exported(eng, h, tmp_path)["xl/worksheets/sheet1.xml"]
    assert 'ref="C3:D4"' in sheet and "$A$3:$A$5" in sheet and "<dataValidations" in sheet
