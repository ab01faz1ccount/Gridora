"""Formulas typed here behave like Excel 365 (a bare range is not intersected); formulas of the file keep
the file's meaning; a typed formula whose result depends on that is stored and exported as a single-cell
array formula and stays editable and undoable."""
from __future__ import annotations

import zipfile

from gridora_contracts.models import CellEdit, NumValue
from support import make_xlsx, read_window

from gridora_engine import create_engine

ROWS = (
    '<row r="1"><c r="A1"><v>1</v></c><c r="B1"><v>2</v></c></row>'
    '<row r="2"><c r="A2"><v>2</v></c><c r="B2"><v>3</v></c></row>'
    '<row r="3"><c r="A3"><v>3</v></c><c r="B3"><v>4</v></c></row>'
    '<row r="4"><c r="A4"><v>4</v></c><c r="B4"><v>5</v></c></row>'
    # file formulas: legacy plain (intersects implicitly -> #VALUE!) and a single-cell array formula
    '<row r="6"><c r="D6"><f>SUM(B1:B4*2)</f><v>0</v></c><c r="E6"><f t="array" ref="E6">SUM(B1:B4*2)</f><v>28</v></c></row>'
)


def sheet_xml(rows: str) -> str:
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
            + rows + "</sheetData></worksheet>")


def opened(tmp_path):
    eng = create_engine({})
    h, wb, _ = eng.import_xlsx(make_xlsx(tmp_path / "t.xlsx", sheet1=sheet_xml(ROWS)))
    return eng, h, wb.sheets[0]


def put(eng, h, s, r, c, f):
    return eng.apply_cell_edits(h, s.id, [CellEdit(r=r, c=c, formula=f)])


def value(eng, h, s, r, c):
    cell = read_window(eng, h, s).get((r, c))
    return cell.v.n if cell is not None and cell.v is not None and cell.v.k == "num" else (cell.v if cell else None)


def sheet_xml_of(path, n=1) -> str:
    return zipfile.ZipFile(path).read(f"xl/worksheets/sheet{n}.xml").decode()


def test_typed_range_arithmetic_is_not_intersected_and_plain_formulas_stay_plain(tmp_path):
    eng, h, s = opened(tmp_path)
    put(eng, h, s, 7, 0, "=SUM(B1:B4*2)")  # row 8: outside the range rows, legacy would give #VALUE!
    assert value(eng, h, s, 7, 0) == 28.0
    put(eng, h, s, 7, 1, "=SUM(B1:B4)")  # a plain range argument means the same in both modes
    assert value(eng, h, s, 7, 1) == 14.0
    out = tmp_path / "o.xlsx"
    eng.export_xlsx(h, out)
    xml = sheet_xml_of(out)
    assert '<c r="A8"' in xml and 't="array" ref="A8"' in xml  # stored as a single-cell array formula
    assert 't="array" ref="B8"' not in xml  # the ordinary formula stays ordinary


def test_if_over_a_range_inside_sum_works_when_typed(tmp_path):
    eng, h, s = opened(tmp_path)
    put(eng, h, s, 7, 0, "=SUM(IF(B1:B4>3,1,0))")
    assert value(eng, h, s, 7, 0) == 2.0


def test_file_formulas_keep_their_meaning(tmp_path):
    eng, h, s = opened(tmp_path)
    eng.recalculate(h)
    assert read_window(eng, h, s)[(5, 3)].v.k == "err"  # legacy plain formula: implicit intersection
    assert value(eng, h, s, 5, 4) == 28.0  # the single-cell array formula


def test_imported_single_cell_array_formula_is_editable(tmp_path):
    eng, h, s = opened(tmp_path)
    assert value(eng, h, s, 5, 4) == 28.0  # the single-cell array formula
    d = put(eng, h, s, 5, 4, "=SUM(B1:B4*3)")  # no longer refused
    assert value(eng, h, s, 5, 4) == 42.0
    eng.apply_delta(h, d, inverse=True)
    assert value(eng, h, s, 5, 4) == 28.0
    assert eng._open[h.id].sheets[0].dirty == set()  # identical to the file again
    out = tmp_path / "o.xlsx"
    eng.export_xlsx(h, out)
    assert 't="array" ref="E6"' in sheet_xml_of(out)


def test_undo_redo_and_reimport_keep_the_array_meaning(tmp_path):
    eng, h, s = opened(tmp_path)
    d = put(eng, h, s, 7, 0, "=SUM(B1:B4*2)")
    eng.apply_delta(h, d, inverse=True)
    assert value(eng, h, s, 7, 0) is None
    eng.apply_delta(h, d, inverse=False)
    assert value(eng, h, s, 7, 0) == 28.0
    out = tmp_path / "o.xlsx"
    eng.export_xlsx(h, out)
    eng2 = create_engine({})
    h2, wb2, _ = eng2.import_xlsx(out)
    s2 = wb2.sheets[0]
    assert read_window(eng2, h2, s2)[(7, 0)].v.n == 28.0
    d2 = put(eng2, h2, s2, 7, 0, "=SUM(B1:B4*5)")  # still editable after the round trip
    assert read_window(eng2, h2, s2)[(7, 0)].v.n == 70.0
    assert d2.after[0].f == "=SUM(B1:B4*5)"
    eng2.apply_cell_edits(h2, s2.id, [CellEdit(r=7, c=0, value=NumValue(n=1.0))])
    assert read_window(eng2, h2, s2)[(7, 0)].v.n == 1.0
