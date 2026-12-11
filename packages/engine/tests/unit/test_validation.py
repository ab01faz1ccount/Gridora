"""Data validation (contract 0.15.0): read the file's rules, make a drop-down list, undo it, export it."""
from __future__ import annotations

import zipfile

from gridora_contracts import ValidationEngine
from gridora_contracts.models import Range, Validation
from support import make_xlsx, sheet_doc

from gridora_engine import create_engine

ROWS = '<row r="1"><c r="A1"><v>1</v></c></row><row r="2"><c r="A2"><v>2</v></c></row>'
FILE_RULES = (
    '<dataValidations count="2">'
    '<dataValidation type="list" allowBlank="1" showErrorMessage="1" errorTitle="Oops" error="Pick one" sqref="B2:B9">'
    '<formula1>"Yes,No,Maybe"</formula1></dataValidation>'
    '<dataValidation type="whole" operator="between" sqref="C1 C3:C5"><formula1>1</formula1><formula2>10</formula2>'
    "</dataValidation></dataValidations>"
    '<pageMargins left="0.7" right="0.7" top="0.75" bottom="0.75" header="0.3" footer="0.3"/>'
)


def book(tmp_path, extra=FILE_RULES):
    eng = create_engine({})
    h, wb, _ = eng.import_xlsx(make_xlsx(tmp_path / "v.xlsx", sheet_doc(ROWS, extra)))
    return eng, h, wb.sheets[0]


def sheet_xml(path) -> str:
    with zipfile.ZipFile(path) as z:
        return z.read("xl/worksheets/sheet1.xml").decode()


def rng(s, r0, c0, r1, c1):
    return Range(sheet_id=s.id, r0=r0, c0=c0, r1=r1, c1=c1)


def test_the_files_rules_are_read(tmp_path):
    eng, h, s = book(tmp_path)
    assert isinstance(eng, ValidationEngine)
    got = eng.get_validations(h, s.id)
    assert [v.kind for v in got] == ["list", "whole"]
    lst, whole = got
    assert lst.items == ["Yes", "No", "Maybe"] and lst.allow_blank and lst.show_error and lst.editable
    assert (lst.error_title, lst.error) == ("Oops", "Pick one")
    assert [(r.r0, r.c0, r.r1, r.c1) for r in lst.ranges] == [(1, 1, 8, 1)]
    assert not whole.editable and (whole.operator, whole.formula1, whole.formula2) == ("between", "1", "10")
    assert [(r.r0, r.c0, r.r1, r.c1) for r in whole.ranges] == [(0, 2, 0, 2), (2, 2, 4, 2)]


def test_a_sheet_without_rules_has_none(tmp_path):
    eng, h, s = book(tmp_path, "")
    assert eng.get_validations(h, s.id) == []


def test_making_a_list_is_undoable_and_redoable(tmp_path):
    eng, h, s = book(tmp_path, "")
    new = Validation(ranges=[rng(s, 0, 4, 9, 4)], kind="list", items=["red", "green"], allow_blank=True, show_error=True)
    delta = eng.set_validations(h, s.id, [new])
    assert delta.kind == "sheet_meta" and delta.before == [] and delta.after == [new]
    assert eng.get_validations(h, s.id) == [new]
    eng.apply_delta(h, delta, inverse=True)
    assert eng.get_validations(h, s.id) == []
    eng.apply_delta(h, delta, inverse=False)
    assert eng.get_validations(h, s.id) == [new]


def test_export_writes_the_rules_in_the_right_place_and_keeps_the_others(tmp_path):
    eng, h, s = book(tmp_path)
    rules = eng.get_validations(h, s.id)
    mine = Validation(ranges=[rng(s, 0, 4, 9, 4)], kind="list", items=["a", "b"], show_error=True)
    eng.set_validations(h, s.id, [rules[1], mine])        # the list of the file is replaced, the whole-number rule kept
    out = tmp_path / "out.xlsx"
    eng.export_xlsx(h, out)
    xml = sheet_xml(out)
    assert xml.index("<dataValidations") < xml.index("<pageMargins") and xml.count("<dataValidation ") == 2
    assert 'sqref="E1:E10"' in xml and "<formula1>\"a,b\"</formula1>" in xml
    assert 'type="whole"' in xml and 'sqref="C1 C3:C5"' in xml and "<formula2>10</formula2>" in xml
    back = create_engine({})
    hb, wb, _ = back.import_xlsx(out)
    assert [v.kind for v in back.get_validations(hb, wb.sheets[0].id)] == ["whole", "list"]


def test_removing_every_rule_removes_the_element(tmp_path):
    eng, h, s = book(tmp_path)
    eng.set_validations(h, s.id, [])
    out = tmp_path / "out.xlsx"
    eng.export_xlsx(h, out)
    assert "<dataValidations" not in sheet_xml(out) and "<pageMargins" in sheet_xml(out)


def test_a_sheet_that_never_had_rules_gets_the_element_before_page_margins(tmp_path):
    eng, h, s = book(tmp_path, '<pageMargins left="0.7" right="0.7" top="0.75" bottom="0.75" header="0.3" footer="0.3"/>')
    eng.set_validations(h, s.id, [Validation(ranges=[rng(s, 0, 0, 4, 0)], items=["x"])])
    out = tmp_path / "out.xlsx"
    eng.export_xlsx(h, out)
    xml = sheet_xml(out)
    assert xml.index("</sheetData>") < xml.index("<dataValidations") < xml.index("<pageMargins")


def test_an_untouched_sheet_keeps_its_rules_byte_for_byte(tmp_path):
    eng, h, s = book(tmp_path)
    from gridora_contracts.models import CellEdit, NumValue

    eng.apply_cell_edits(h, s.id, [CellEdit(r=0, c=0, value=NumValue(n=7))])
    out = tmp_path / "out.xlsx"
    eng.export_xlsx(h, out)
    assert FILE_RULES.split("<pageMargins")[0] in sheet_xml(out)


def test_unknown_sheet_and_special_characters(tmp_path):
    eng, h, s = book(tmp_path, "")
    import pytest

    from gridora_engine.errors import GridoraEngineError

    with pytest.raises(GridoraEngineError):
        eng.get_validations(h, "nope")
    eng.set_validations(h, s.id, [Validation(ranges=[rng(s, 0, 0, 0, 0)], items=["a&b", "c<d"], error='say "no"', show_error=True)])
    out = tmp_path / "out.xlsx"
    eng.export_xlsx(h, out)
    back = create_engine({})
    hb, wb, _ = back.import_xlsx(out)
    got = back.get_validations(hb, wb.sheets[0].id)[0]
    assert got.items == ["a&b", "c<d"] and got.error == 'say "no"'


def test_a_tick_box_marker_survives_a_download_and_shows_no_message_in_excel(tmp_path):
    eng, h, s = book(tmp_path)
    box = Validation(ranges=[rng(s, 0, 4, 9, 4)], kind="list", items=["Done", "Not done"], prompt_title="gridora:check", show_dropdown=False)
    eng.set_validations(h, s.id, [box])
    out = tmp_path / "box.xlsx"
    eng.export_xlsx(h, out)
    assert "showInputMessage" not in sheet_xml(out)          # Excel shows no pop-up for the marker
    back = create_engine({})
    hb, wb, _ = back.import_xlsx(out)
    got = back.get_validations(hb, wb.sheets[0].id)[0]
    assert got.prompt_title == "gridora:check" and got.items == ["Done", "Not done"]
