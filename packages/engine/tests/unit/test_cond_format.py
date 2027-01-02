"""Conditional formatting (contract 0.16.0): read the file's rules, make rules, undo, look of cells, export."""
from __future__ import annotations

import re
import zipfile

import pytest
from gridora_contracts import ConditionalFormatEngine
from gridora_contracts.models import CellEdit, ConditionalFormat, NumValue, Range
from support import make_xlsx, sheet_doc

from gridora_engine import create_engine
from gridora_engine.errors import GridoraEngineError

ROWS = "".join(
    f'<row r="{i}"><c r="A{i}"><v>{v}</v></c><c r="B{i}" t="inlineStr"><is><t>{t}</t></is></c></row>'
    for i, (v, t) in enumerate([(1, "apple"), (5, "Banana"), (9, "apple"), (12, "cherry"), (5, "date")], start=1)
)
STYLES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    '<fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts>'
    '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
    '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    '<cellXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/></cellXfs>'
    '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
    '<dxfs count="1"><dxf><font><b/><color rgb="FF9C0006"/></font>'
    '<fill><patternFill><bgColor rgb="FFFFC7CE"/></patternFill></fill></dxf></dxfs>'
    '</styleSheet>'
)
FILE_RULES = (
    '<conditionalFormatting sqref="A1:A5">'
    '<cfRule type="cellIs" dxfId="0" priority="2" operator="greaterThan"><formula>8</formula></cfRule>'
    '<cfRule type="colorScale" priority="1"><colorScale><cfvo type="min"/><cfvo type="max"/>'
    '<color rgb="FFFF0000"/><color rgb="FF00FF00"/></colorScale></cfRule></conditionalFormatting>'
    '<conditionalFormatting sqref="B1:B5"><cfRule type="containsText" dxfId="0" priority="3" operator="containsText" text="an">'
    '<formula>NOT(ISERROR(SEARCH("an",B1)))</formula></cfRule></conditionalFormatting>'
    '<pageMargins left="0.7" right="0.7" top="0.75" bottom="0.75" header="0.3" footer="0.3"/>'
)


def book(tmp_path, extra=FILE_RULES, styles=STYLES):
    eng = create_engine({})
    path = make_xlsx(tmp_path / "c.xlsx", sheet_doc(ROWS, extra), xl__styles_xml=styles)
    h, wb, _ = eng.import_xlsx(path)
    return eng, h, wb.sheets[0]


def rng(s, r0, c0, r1, c1):
    return Range(sheet_id=s.id, r0=r0, c0=c0, r1=r1, c1=c1)


def sheet_xml(path) -> str:
    with zipfile.ZipFile(path) as z:
        return z.read("xl/worksheets/sheet1.xml").decode()


def styles_xml(path) -> str:
    with zipfile.ZipFile(path) as z:
        return z.read("xl/styles.xml").decode()


def rule(s, r0, c0, r1, c1, **kw) -> ConditionalFormat:
    return ConditionalFormat(ranges=[rng(s, r0, c0, r1, c1)], **kw)


def looks(eng, h, s, rows=5, cols=2):
    got = eng.conditional_look(h, s.id, 0, 0, rows, cols)
    return {(c.r, c.c): (c.fill_color, c.font_color, c.bold) for c in got.cells}


def test_the_files_rules_are_read_in_priority_order_with_their_looks(tmp_path):
    eng, h, s = book(tmp_path)
    assert isinstance(eng, ConditionalFormatEngine)
    got = eng.get_conditional_formats(h, s.id)
    assert [r.kind for r in got] == ["other", "cellIs", "containsText"]
    scale, gt, text = got
    assert not scale.editable and scale.raw and "colorScale" in scale.raw
    assert (gt.operator, gt.formula1, gt.dxf_id, gt.editable) == ("greaterThan", "8", 0, True)
    assert (gt.fill_color, gt.font_color, gt.bold) == ("#FFC7CE", "#9C0006", True)
    assert text.text == "an" and text.dxf_id == 0


def test_a_sheet_without_rules_has_none(tmp_path):
    eng, h, s = book(tmp_path, "")
    assert eng.get_conditional_formats(h, s.id) == []
    assert eng.conditional_look(h, s.id, 0, 0, 5, 2).cells == []


def test_cells_get_the_look_of_the_rules_that_hit_them(tmp_path):
    eng, h, s = book(tmp_path)
    got = looks(eng, h, s)
    red = ("#FFC7CE", "#9C0006", True)
    assert got == {(2, 0): red, (3, 0): red, (1, 1): red}      # 9 and 12 are above 8; "Banana" contains "an"


def test_between_text_duplicates_unique_and_first_rule_wins(tmp_path):
    eng, h, s = book(tmp_path, "")
    eng.set_conditional_formats(h, s.id, [
        rule(s, 0, 0, 4, 0, kind="cellIs", operator="between", formula1="5", formula2="9", fill_color="#00FF00"),
        rule(s, 0, 0, 4, 0, kind="cellIs", operator="equal", formula1="5", fill_color="#FF0000", font_color="#0000FF"),
        rule(s, 0, 0, 4, 0, kind="duplicateValues", bold=True),
        rule(s, 0, 1, 4, 1, kind="containsText", text="APP", font_color="#123456"),
        rule(s, 0, 1, 4, 1, kind="uniqueValues", fill_color="#EEEEEE"),
    ])
    got = looks(eng, h, s)
    assert got[(1, 0)] == ("#00FF00", "#0000FF", True)   # 5 is between (fill wins), equal adds the font, duplicate adds bold
    assert got[(4, 0)] == ("#00FF00", "#0000FF", True)
    assert got[(2, 0)] == ("#00FF00", None, False)       # 9 between, not duplicate
    assert (0, 0) not in got and (3, 0) not in got
    assert got[(0, 1)] == (None, "#123456", False)       # "apple" is there twice: contains "app" (any case), not unique
    assert got[(3, 1)] == ("#EEEEEE", None, False)       # "cherry" appears once


def test_making_rules_is_undoable_and_redoable(tmp_path):
    eng, h, s = book(tmp_path, "")
    new = rule(s, 0, 0, 4, 0, kind="cellIs", operator="greaterThan", formula1="5", fill_color="#FFFF00")
    delta = eng.set_conditional_formats(h, s.id, [new])
    assert delta.kind == "sheet_meta" and delta.what == "conditional_formats"
    assert delta.cf_before == [] and delta.cf_after == [new]
    assert eng.get_conditional_formats(h, s.id) == [new]
    eng.apply_delta(h, delta, inverse=True)
    assert eng.get_conditional_formats(h, s.id) == []
    eng.apply_delta(h, delta, inverse=False)
    assert eng.get_conditional_formats(h, s.id) == [new]


def test_export_appends_the_new_look_and_keeps_the_files_rules(tmp_path):
    eng, h, s = book(tmp_path)
    kept = eng.get_conditional_formats(h, s.id)
    new = rule(s, 0, 0, 4, 0, kind="cellIs", operator="lessThan", formula1="5", fill_color="#FFFF00", bold=True)
    eng.set_conditional_formats(h, s.id, [*kept, new])
    out = tmp_path / "out.xlsx"
    eng.export_xlsx(h, out)
    xml, st = sheet_xml(out), styles_xml(out)
    assert xml.index("</sheetData>") < xml.index("<conditionalFormatting") < xml.index("<pageMargins")
    assert xml.count("<conditionalFormatting") == 4 and "colorScale" in xml and "<cfvo type=\"min\"/>" in xml
    assert 'type="cellIs" dxfId="1" priority="4" operator="lessThan"' in xml     # the new look is dxf 1, the file's stays 0
    assert 'dxfId="0" priority="2" operator="greaterThan"' in xml
    assert st.count("<dxf>") == 2 and '<dxfs count="2">' in st
    assert "FF9C0006" in st and "FFFFFF00" in st and st.index("</cellStyles>") < st.index("<dxfs")
    back = create_engine({})
    hb, wb, _ = back.import_xlsx(out)
    again = back.get_conditional_formats(hb, wb.sheets[0].id)
    assert [r.kind for r in again] == [r.kind for r in [*kept, new]] or len(again) == 4
    mine = next(r for r in again if r.operator == "lessThan")
    assert (mine.fill_color, mine.bold, mine.formula1) == ("#FFFF00", True, "5")


def test_a_workbook_without_dxfs_gets_the_section(tmp_path):
    plain = re.sub(r"<dxfs.*?</dxfs>", "", STYLES)
    eng, h, s = book(tmp_path, "", plain)
    eng.set_conditional_formats(h, s.id, [rule(s, 0, 0, 4, 0, kind="duplicateValues", fill_color="#FF0000")])
    out = tmp_path / "out.xlsx"
    eng.export_xlsx(h, out)
    assert '<dxfs count="1">' in styles_xml(out) and 'type="duplicateValues" dxfId="0"' in sheet_xml(out)


def test_removing_every_rule_removes_the_elements(tmp_path):
    eng, h, s = book(tmp_path)
    eng.set_conditional_formats(h, s.id, [])
    out = tmp_path / "out.xlsx"
    eng.export_xlsx(h, out)
    assert "<conditionalFormatting" not in sheet_xml(out) and "<pageMargins" in sheet_xml(out)


def test_rules_go_before_the_data_validations(tmp_path):
    tail = '<dataValidations count="1"><dataValidation type="list" sqref="C1"><formula1>"a,b"</formula1></dataValidation></dataValidations>'
    eng, h, s = book(tmp_path, tail)
    eng.set_conditional_formats(h, s.id, [rule(s, 0, 0, 0, 0, kind="uniqueValues", bold=True)])
    out = tmp_path / "out.xlsx"
    eng.export_xlsx(h, out)
    xml = sheet_xml(out)
    assert xml.index("<conditionalFormatting") < xml.index("<dataValidations")


def test_an_untouched_sheet_keeps_its_rules_byte_for_byte(tmp_path):
    eng, h, s = book(tmp_path)
    eng.apply_cell_edits(h, s.id, [CellEdit(r=0, c=0, value=NumValue(n=7))])
    out = tmp_path / "out.xlsx"
    eng.export_xlsx(h, out)
    assert FILE_RULES.split("<pageMargins")[0] in sheet_xml(out)
    assert styles_xml(out).count("<dxf>") == 1


def test_text_with_quotes_and_unknown_sheet(tmp_path):
    eng, h, s = book(tmp_path, "")
    with pytest.raises(GridoraEngineError):
        eng.get_conditional_formats(h, "nope")
    eng.set_conditional_formats(h, s.id, [rule(s, 0, 1, 4, 1, kind="containsText", text='a"b&c', fill_color="#ABCDEF")])
    out = tmp_path / "out.xlsx"
    eng.export_xlsx(h, out)
    back = create_engine({})
    hb, wb, _ = back.import_xlsx(out)
    got = back.get_conditional_formats(hb, wb.sheets[0].id)[0]
    assert got.kind == "containsText" and got.text == 'a"b&c' and got.fill_color == "#ABCDEF"


def test_a_new_rule_moves_with_inserted_rows(tmp_path):
    eng, h, s = book(tmp_path, "")
    eng.set_conditional_formats(h, s.id, [rule(s, 0, 0, 4, 0, kind="duplicateValues", bold=True)])
    eng.apply_structure_change(h, {"type": "axis_shift", "sheet_id": s.id, "axis": "row", "op": "insert", "at": 0, "count": 2})
    (got,) = eng.get_conditional_formats(h, s.id)
    assert (got.ranges[0].r0, got.ranges[0].r1) == (2, 6)
    out = tmp_path / "moved.xlsx"
    eng.export_xlsx(h, out)
    h2, wb2, _ = eng.import_xlsx(out)
    assert eng.get_conditional_formats(h2, wb2.sheets[0].id)[0].ranges[0].r0 == 2
