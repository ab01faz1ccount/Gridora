"""The header filter: which rows it hides, the values for its menu, SUBTOTAL, and the xlsx file it reads and writes."""
from __future__ import annotations

import pytest
from gridora_contracts.models import CellEdit, StrValue
from support import make_xlsx, read_parts, read_window, sheet_doc

from gridora_engine import create_engine
from gridora_engine.csvio.options import CsvImportOptions
from gridora_engine.errors import GridoraEngineError
from gridora_engine.model.dates import iso_to_serial

CSV = "City,Sales\nTehran,10\nShiraz,20\ntehran,30\nTabriz,40\n,50\nShiraz,60\n"  # rows 1..6 are data (0-based)


def book(tmp_path, text=CSV):
    eng = create_engine({})
    p = tmp_path / "t.csv"
    p.write_text(text, encoding="utf-8")
    h, wb = eng.import_csv(p, CsvImportOptions())
    return eng, h, wb.sheets[0]


def spec(columns=None, r1=6, c1=1):
    return {"range": {"r0": 0, "c0": 0, "r1": r1, "c1": c1}, "columns": columns or {}}


def only(*pairs, exclude=False):
    return {"keys": [list(p) for p in pairs], "exclude": exclude}


def conflict(fn):
    with pytest.raises(GridoraEngineError) as e:
        fn()
    return e.value.code, e.value.reason


def test_a_filter_hides_the_rows_its_values_reject_and_ignores_case(tmp_path):
    eng, h, s = book(tmp_path)
    out = eng.set_autofilter(h, s.id, spec({"0": only(("t:tehran", "Tehran"))}))
    assert out["hidden"] == [[2, 2], [4, 6]]  # Tehran and tehran stay
    assert out["filter"]["columns"]["0"]["keys"] == [["t:tehran", "Tehran"]]
    assert eng.get_autofilter(h, s.id) == out


def test_all_except_and_blank_values(tmp_path):
    eng, h, s = book(tmp_path)
    assert eng.set_autofilter(h, s.id, spec({"0": only(("t:shiraz", "Shiraz"), exclude=True)}))["hidden"] == [[2, 2], [6, 6]]
    assert eng.set_autofilter(h, s.id, spec({"0": only(("b", ""))}))["hidden"] == [[1, 4], [6, 6]]


def test_two_columns_both_must_accept(tmp_path):
    eng, h, s = book(tmp_path)
    cols = {"0": only(("t:shiraz", "Shiraz")), "1": only(("t:60", "60"), ("t:10", "10"))}
    assert eng.set_autofilter(h, s.id, spec(cols))["hidden"] == [[1, 5]]  # only Shiraz/60 remains


def test_clearing_shows_every_row_again(tmp_path):
    eng, h, s = book(tmp_path)
    eng.set_autofilter(h, s.id, spec({"0": only(("b", ""))}))
    assert eng.set_autofilter(h, s.id, None) == {"filter": None, "hidden": []}


def test_menu_values_are_sorted_counted_and_follow_the_other_columns(tmp_path):
    eng, h, s = book(tmp_path)
    eng.set_autofilter(h, s.id, spec())
    city = eng.filter_values(h, s.id, 0)
    assert [(e["label"], e["count"], e["selected"]) for e in city["entries"]] == [
        ("Shiraz", 2, True), ("Tabriz", 1, True), ("Tehran", 2, True), ("", 1, True)]  # blanks last
    assert eng.filter_values(h, s.id, 1)["entries"][0] == {"key": "t:10", "label": "10", "kind": "num", "count": 1, "selected": True}
    assert [e["label"] for e in eng.filter_values(h, s.id, 1)["entries"]] == ["10", "20", "30", "40", "50", "60"]  # numbers by value
    eng.set_autofilter(h, s.id, spec({"0": only(("t:tehran", "Tehran"))}))
    assert [e["label"] for e in eng.filter_values(h, s.id, 1)["entries"]] == ["10", "30"]  # only visible rows count
    city = eng.filter_values(h, s.id, 0)  # a column's own filter does not narrow its own list
    assert len(city["entries"]) == 4 and [e["selected"] for e in city["entries"]] == [False, False, True, False]
    assert [e["label"] for e in eng.filter_values(h, s.id, 0, search="sh")["entries"]] == ["Shiraz"]


def test_menu_values_of_dates_and_formatted_numbers(tmp_path):
    from gridora_contracts.models import DateValue, Range

    eng, h, s = book(tmp_path, "d,n\n1,0.5\n2,0.25\n3,0.5\n")
    eng.format_cells(h, Range(sheet_id=s.id, r0=1, c0=0, r1=3, c1=0), {"number_format": "yyyy-mm-dd"})
    eng.apply_cell_edits(h, s.id, [CellEdit(r=1, c=0, value=DateValue(iso="2024-07-31")),
                                   CellEdit(r=2, c=0, value=DateValue(iso="2024-07-31")),
                                   CellEdit(r=3, c=0, value=DateValue(iso="2024-08-01"))])
    eng.format_cells(h, Range(sheet_id=s.id, r0=1, c0=1, r1=3, c1=1), {"number_format": "0%"})
    eng.set_autofilter(h, s.id, spec(r1=3))
    d = eng.filter_values(h, s.id, 0)["entries"]
    assert [(e["kind"], e["iso"], e["count"]) for e in d] == [("date", "2024-07-31", 2), ("date", "2024-08-01", 1)]
    n = eng.filter_values(h, s.id, 1)["entries"]
    assert [(e["label"], e["count"]) for e in n] == [("25%", 1), ("50%", 2)]  # as the format shows them
    day = int(iso_to_serial("2024-07-31"))
    assert eng.set_autofilter(h, s.id, spec({"0": only((f"d:{day}", "2024-07-31"))}, r1=3))["hidden"] == [[3, 3]]


def test_editing_a_cell_does_not_rerun_the_filter_but_setting_it_again_does(tmp_path):
    eng, h, s = book(tmp_path)
    keep = spec({"0": only(("t:tehran", "Tehran"))})
    eng.set_autofilter(h, s.id, keep)
    eng.apply_cell_edits(h, s.id, [CellEdit(r=1, c=0, value=StrValue(s="Qom"))])
    assert eng.get_autofilter(h, s.id)["hidden"] == [[2, 2], [4, 6]]  # the edited row stays where it was
    assert eng.set_autofilter(h, s.id, keep)["hidden"] == [[1, 2], [4, 6]]


def test_subtotal_skips_filtered_rows_and_sum_does_not(tmp_path):
    eng, h, s = book(tmp_path)
    eng.apply_cell_edits(h, s.id, [CellEdit(r=0, c=3, formula="=SUBTOTAL(9,B2:B7)"), CellEdit(r=1, c=3, formula="=SUBTOTAL(109,B2:B7)"),
                                   CellEdit(r=2, c=3, formula="=SUM(B2:B7)"), CellEdit(r=3, c=3, formula="=AGGREGATE(9,5,B2:B7)"),
                                   CellEdit(r=4, c=3, formula="=AGGREGATE(9,6,B2:B7)")])
    nums = lambda: [read_window(eng, h, s)[r, 3].v.n for r in range(5)]
    assert nums() == [210, 210, 210, 210, 210]
    eng.set_autofilter(h, s.id, spec({"0": only(("t:tehran", "Tehran"))}))
    assert nums() == [40, 40, 210, 40, 210]  # SUBTOTAL both ways and AGGREGATE option 5 skip them; option 6 only errors
    eng.set_autofilter(h, s.id, None)
    assert nums() == [210, 210, 210, 210, 210]


def test_a_bad_filter_is_refused(tmp_path):
    eng, h, s = book(tmp_path)
    bad = [
        None if False else {"range": {"r0": 0, "c0": 0, "r1": 6, "c1": 1}, "columns": {"5": only(("b", ""))}},
        {"range": {"r0": 3, "c0": 0, "r1": 2, "c1": 1}},
        {"range": {"r0": 0, "c0": 0, "r1": 2_000_000, "c1": 1}},
        {"range": {"r0": 0, "c0": 0, "r1": 3, "c1": 1}, "columns": {"0": only(("x:nope", "x"))}},
        {"range": {"r0": 0, "c0": 0, "r1": 3, "c1": 1}, "columns": {"0": {"keys": "all"}}},
        {"range": {"r0": "0", "c0": 0, "r1": 3, "c1": 1}},
        {"columns": {}},
        "filter",
    ]
    for b in bad:
        assert conflict(lambda b=b: eng.set_autofilter(h, s.id, b)) == ("validation_failed", "filter.bad_spec")
    assert conflict(lambda: eng.filter_values(h, s.id, 0))[1] == "filter.no_such_column"  # no filter set yet


def test_rows_cannot_be_inserted_around_a_filter(tmp_path):
    eng, h, s = book(tmp_path)
    eng.set_autofilter(h, s.id, spec({"0": only(("b", ""))}))
    change = {"type": "axis_shift", "sheet_id": s.id, "axis": "row", "op": "insert", "at": 2, "count": 1}
    assert conflict(lambda: eng.apply_structure_change(h, change)) == ("operation_conflict", "structure.unsupported_feature")
    eng.set_autofilter(h, s.id, None)  # the sheet still reads as changed until saved
    assert conflict(lambda: eng.apply_structure_change(h, change))[0] == "operation_conflict"


def test_current_region(tmp_path):
    eng, h, s = book(tmp_path, "a,b,,x\n1,2,,\n3,4,,\n,,,\n,,,\n9,,,\n")
    assert eng.current_region(h, s.id, 1, 0) == {"r0": 0, "c0": 0, "r1": 2, "c1": 1}
    assert eng.current_region(h, s.id, 5, 0) == {"r0": 5, "c0": 0, "r1": 5, "c1": 0}
    assert eng.current_region(h, s.id, 40, 9) == {"r0": 40, "c0": 9, "r1": 40, "c1": 9}  # nothing there: just that cell


# -- files ---------------------------------------------------------------------------------------
def cells(rows):
    out = []
    for i, (city, sales) in enumerate(rows, start=1):
        a = f'<c r="A{i}" t="inlineStr"><is><t>{city}</t></is></c>' if city else ""
        out.append((i, a + f'<c r="B{i}"><v>{sales}</v></c>'))
    return out


HID = ' hidden="1"'


def xlsx_rows(hidden=()):
    data = [("City", 0), ("Tehran", 10), ("Shiraz", 20), ("tehran", 30), ("Tabriz", 40), ("", 50), ("Shiraz", 60)]
    return "".join(f'<row r="{i}"{HID if i in hidden else ""}>{x}</row>' for i, x in cells(data))


FILTER = '<autoFilter ref="A1:B7"><filterColumn colId="0"><filters><filter val="Tehran"/></filters></filterColumn></autoFilter>'
TAIL = '<pageMargins left="0.7" right="0.7" top="0.75" bottom="0.75" header="0.3" footer="0.3"/>'


def xbook(tmp_path, children=FILTER + TAIL, hidden=(3, 5, 6, 7), name="x.xlsx"):
    eng = create_engine({})
    path = make_xlsx(tmp_path / name, sheet_doc(xlsx_rows(hidden), children))
    h, wb, _ = eng.import_xlsx(path)
    return eng, h, wb.sheets[0], path


def sheet_xml(path):
    return read_parts(path)["xl/worksheets/sheet1.xml"].decode()


def test_a_files_filter_is_read_with_the_rows_the_file_hides(tmp_path):
    eng, h, s, _ = xbook(tmp_path)
    got = eng.get_autofilter(h, s.id)
    assert got["filter"]["range"] == {"r0": 0, "c0": 0, "r1": 6, "c1": 1}
    assert got["filter"]["columns"] == {"0": {"keys": [["t:tehran", "Tehran"]], "exclude": False}} and not got["filter"]["locked"]
    assert got["hidden"] == [[2, 2], [4, 6]]  # exactly the file's hidden rows (rows 3, 5, 6, 7 in A1 numbering)


def test_an_untouched_file_exports_the_same_sheet_bytes(tmp_path):
    eng, h, _s, path = xbook(tmp_path)
    out = tmp_path / "out.xlsx"
    eng.export_xlsx(h, out)
    assert sheet_xml(out) == sheet_xml(path)


def test_changing_a_files_filter_rewrites_filter_and_hidden_rows_in_place(tmp_path):
    eng, h, s, _ = xbook(tmp_path)
    eng.set_autofilter(h, s.id, spec({"0": only(("t:shiraz", "Shiraz"))}))
    out = tmp_path / "out.xlsx"
    eng.export_xlsx(h, out)
    xml = sheet_xml(out)
    assert 'filter val="Shiraz"' in xml and "Tehran" not in xml.split("<sheetData>")[0] + xml.split("</sheetData>")[1]
    assert xml.index("<autoFilter") < xml.index("<pageMargins") and xml.count("<autoFilter") == 1  # schema order
    openpyxl = pytest.importorskip("openpyxl")  # a cross-check by another reader; CI does not install it

    ws = openpyxl.load_workbook(out)["Sheet1"] if "Sheet1" in openpyxl.load_workbook(out).sheetnames else openpyxl.load_workbook(out).worksheets[0]
    assert ws.auto_filter.ref == "A1:B7"
    assert ws.auto_filter.filterColumn[0].filters.filter == ["Shiraz"]
    assert [r for r in range(1, 8) if ws.row_dimensions[r].hidden] == [2, 4, 5, 6]  # everything but the two Shiraz rows
    back = create_engine({})
    hb, wb, _ = back.import_xlsx(out)
    assert back.get_autofilter(hb, wb.sheets[0].id) == eng.get_autofilter(h, s.id)  # reads back as it was set


def test_clearing_a_files_filter_removes_it_and_shows_its_rows(tmp_path):
    eng, h, s, _ = xbook(tmp_path)
    eng.set_autofilter(h, s.id, None)
    out = tmp_path / "out.xlsx"
    eng.export_xlsx(h, out)
    xml = sheet_xml(out)
    assert "<autoFilter" not in xml and "hidden=" not in xml and "<pageMargins" in xml
    back = create_engine({})
    hb, wb, _ = back.import_xlsx(out)
    assert back.get_autofilter(hb, wb.sheets[0].id) == {"filter": None, "hidden": []}


def test_a_filter_made_here_goes_before_the_later_elements_and_rows_by_hand_stay_hidden(tmp_path):
    eng, h, s, _ = xbook(tmp_path, children='<mergeCells count="1"><mergeCell ref="D1:E1"/></mergeCells>' + TAIL, hidden=(2,))
    assert eng.get_autofilter(h, s.id) == {"filter": None, "hidden": [[1, 1]]}  # row 2 hidden by hand
    eng.set_autofilter(h, s.id, spec())  # arrows only: the hand-hidden row is left alone
    assert eng.get_autofilter(h, s.id)["hidden"] == [[1, 1]]
    eng.set_autofilter(h, s.id, spec({"0": only(("t:tabriz", "Tabriz"))}))  # criteria decide every row, hand-hidden ones included
    assert eng.get_autofilter(h, s.id)["hidden"] == [[1, 3], [5, 6]]
    out = tmp_path / "out.xlsx"
    eng.export_xlsx(h, out)
    xml = sheet_xml(out)
    assert xml.index("<sheetData>") < xml.index("<autoFilter") < xml.index("<mergeCells") < xml.index("<pageMargins")
    assert xml.count('hidden="1"') == 5


def test_a_hidden_row_without_cells_is_written_too(tmp_path):
    eng, h, s, _ = xbook(tmp_path, children=TAIL, hidden=())
    eng.set_autofilter(h, s.id, spec({"0": only(("t:tehran", "Tehran"))}, r1=9))  # rows 8..10 have no <row> element
    out = tmp_path / "out.xlsx"
    eng.export_xlsx(h, out)
    xml = sheet_xml(out)
    assert '<row r="8" hidden="1">' in xml and '<row r="11"' not in xml


def test_a_filter_with_conditions_is_kept_but_not_editable(tmp_path):
    custom = ('<autoFilter ref="A1:B7"><filterColumn colId="1"><customFilters><customFilter operator="greaterThan" val="25"/>'
              '</customFilters></filterColumn></autoFilter>')
    eng, h, s, path = xbook(tmp_path, children=custom + TAIL, hidden=(2, 3))
    got = eng.get_autofilter(h, s.id)
    assert got["filter"]["locked"] is True and got["hidden"] == [[1, 2]]
    assert conflict(lambda: eng.set_autofilter(h, s.id, spec()))[1] == "filter.locked"
    out = tmp_path / "same.xlsx"
    eng.export_xlsx(h, out)
    assert sheet_xml(out) == sheet_xml(path)  # never rewritten
    assert eng.set_autofilter(h, s.id, None)["hidden"] == []  # removing it is fine


def test_date_groups_by_day_become_dates(tmp_path):
    f = ('<autoFilter ref="A1:B7"><filterColumn colId="0"><filters blank="1"><dateGroupItem year="2024" month="7" day="31" '
         'dateTimeGrouping="day"/></filters></filterColumn></autoFilter>')
    eng, h, s, _ = xbook(tmp_path, children=f + TAIL, hidden=())
    keys = dict(eng.get_autofilter(h, s.id)["filter"]["columns"]["0"]["keys"])
    assert keys == {"b": "", f"d:{int(iso_to_serial('2024-07-31'))}": "2024-07-31"}
    eng.set_autofilter(h, s.id, eng.get_autofilter(h, s.id)["filter"] | {"locked": False})
    out = tmp_path / "out.xlsx"
    eng.export_xlsx(h, out)
    assert '<filters blank="1"><dateGroupItem year="2024" month="7" day="31" dateTimeGrouping="day"/></filters>' in sheet_xml(out)


def test_an_all_except_filter_is_written_as_the_values_that_stay(tmp_path):
    eng, h, s = book(tmp_path)
    eng.set_autofilter(h, s.id, spec({"0": only(("t:shiraz", "Shiraz"), ("b", ""), exclude=True)}))
    out = tmp_path / "out.xlsx"
    eng.export_xlsx(h, out)
    xml = sheet_xml(out)
    assert '<filters><filter val="Tabriz"/><filter val="Tehran"/></filters>' in xml.replace("\n", "")  # blanks were excluded too
    openpyxl = pytest.importorskip("openpyxl")  # a cross-check by another reader; CI does not install it

    ws = openpyxl.load_workbook(out).worksheets[0]
    assert ws.auto_filter.ref == "A1:B7"
    assert [r for r in range(1, 8) if ws.row_dimensions[r].hidden] == [3, 6, 7]


def test_a_sheet_with_an_excel_table_has_its_own_arrows(tmp_path):
    eng = create_engine({})
    path = make_xlsx(tmp_path / "t.xlsx", sheet_doc(xlsx_rows(), '<tableParts count="1"><tablePart r:id="rId1"/></tableParts>'))
    h, wb, _ = eng.import_xlsx(path)
    assert conflict(lambda: eng.set_autofilter(h, wb.sheets[0].id, spec()))[1] == "filter.sheet_has_table"


def test_a_filter_after_deleting_a_row_works_and_exports(tmp_path):
    """Delete a row, then filter: no 'save first' refusal; the saved file has the filter and the right hidden rows."""
    eng, h, s, _ = xbook(tmp_path, children=TAIL, hidden=(6,))  # row 6 hidden by hand in the file
    eng.apply_structure_change(h, {"type": "axis_shift", "sheet_id": s.id, "axis": "row", "op": "delete", "at": 1, "count": 1})
    # now: City / Shiraz / tehran / Tabriz / "" / Shiraz  (the hand-hidden row moved up to index 4)
    out_view = eng.set_autofilter(h, s.id, spec({"0": only(("t:shiraz", "Shiraz"))}, r1=5))
    assert out_view["hidden"] == [[2, 4]]  # tehran, Tabriz and the blank row; the hand-hidden row is released by criteria
    out = tmp_path / "out.xlsx"
    eng.export_xlsx(h, out)
    xml = sheet_xml(out)
    assert xml.count("<autoFilter") == 1 and 'filter val="Shiraz"' in xml and xml.index("<autoFilter") < xml.index("<pageMargins")
    back = create_engine({})
    hb, wb, _ = back.import_xlsx(out)
    got = back.get_autofilter(hb, wb.sheets[0].id)
    assert got["hidden"] == [[2, 4]] and got["filter"]["range"] == {"r0": 0, "c0": 0, "r1": 5, "c1": 1}
    eng.set_autofilter(h, s.id, None)  # and clearing it afterwards is fine too
    out2 = tmp_path / "out2.xlsx"
    eng.export_xlsx(h, out2)
    assert "<autoFilter" not in sheet_xml(out2)
