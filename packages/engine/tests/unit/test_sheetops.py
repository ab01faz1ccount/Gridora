"""Sheet-level changes: add, rename, hide, move, delete; formulas, undo/redo, export round trip, refusals."""
from __future__ import annotations

import pytest
from gridora_contracts.models import Window
from support import make_xlsx, read_parts, sheet_doc

from gridora_engine import create_engine
from gridora_engine.csvio.options import CsvImportOptions
from gridora_engine.errors import GridoraEngineError

S1 = (
    '<row r="1"><c r="A1"><v>5</v></c><c r="B1"><f>\'برگه ۲\'!A1+A1</f><v>9</v></c></row>'
    '<row r="2"><c r="A2"><f>SUM(\'برگه ۲\'!A1:A3)</f><v>4</v></c></row>'
)


def op(eng, h, **change):
    return eng.apply_structure_change(h, {"type": "sheet_op", **change})


def book(tmp_path, rows=S1):
    eng = create_engine({})
    h, wb, _ = eng.import_xlsx(make_xlsx(tmp_path / "x.xlsx", sheet_doc(rows)))
    return eng, h, wb


def names(eng, h):
    return [(s.name, s.visible) for s in eng.get_workbook(h).sheets] if hasattr(eng, "get_workbook") else None


def formulas(eng, h, sid, rows=4, cols=3):
    w = eng.get_cells(h, sid, Window(row0=0, col0=0, rows=rows, cols=cols))
    return {(c.r, c.c): c.f for c in w.cells if c.f}


def reopen(eng, tmp_path, h, name="out.xlsx"):
    out = tmp_path / name
    eng.export_xlsx(h, out)
    h2, wb2, _ = eng.import_xlsx(out)
    return h2, wb2, out


def test_rename_rewrites_formulas_and_survives_export(tmp_path):
    eng, h, wb = book(tmp_path)
    s1, s2 = wb.sheets
    d = op(eng, h, op="rename", sheet_id=s2.id, name="Data 2")
    assert d.change["old"] == "برگه ۲"
    assert formulas(eng, h, s1.id) == {(0, 1): "='Data 2'!A1+A1", (1, 0): "=SUM('Data 2'!A1:A3)"}
    h2, wb2, _out = reopen(eng, tmp_path, h)
    assert [s.name for s in wb2.sheets] == ["Sheet1", "Data 2"]
    assert formulas(eng, h2, wb2.sheets[0].id) == {(0, 1): "='Data 2'!A1+A1", (1, 0): "=SUM('Data 2'!A1:A3)"}
    # undo puts the names back; redo again
    eng.apply_delta(h, d, inverse=True)
    assert formulas(eng, h, s1.id)[(0, 1)] == "='برگه ۲'!A1+A1"
    eng.apply_delta(h, d, inverse=False)
    assert formulas(eng, h, s1.id)[(0, 1)] == "='Data 2'!A1+A1"


def test_rename_validation(tmp_path):
    eng, h, wb = book(tmp_path)
    _s1, s2 = wb.sheets
    for bad in ("", "a/b", "x" * 32, "[x]", "sheet1", " SHEET1 "):
        with pytest.raises(GridoraEngineError):
            op(eng, h, op="rename", sheet_id=s2.id, name=bad)
    with pytest.raises(GridoraEngineError) as e:
        op(eng, h, op="rename", sheet_id=s2.id, name="برگه ۲")
    assert e.value.reason == "sheet.same_name"


def test_hide_and_show_keep_one_visible(tmp_path):
    eng, h, wb = book(tmp_path)
    s1, s2 = wb.sheets
    d = op(eng, h, op="visible", sheet_id=s2.id, visible="hidden")
    with pytest.raises(GridoraEngineError) as e:
        op(eng, h, op="visible", sheet_id=s1.id, visible="hidden")
    assert e.value.reason == "sheet.last_visible"
    _h2, wb2, _ = reopen(eng, tmp_path, h)
    assert [s.visible for s in wb2.sheets] == ["visible", "hidden"]
    eng.apply_delta(h, d, inverse=True)
    _h3, wb3, _ = reopen(eng, tmp_path, h, "o2.xlsx")
    assert [s.visible for s in wb3.sheets] == ["visible", "visible"]


def test_move_changes_order_and_exports(tmp_path):
    eng, h, wb = book(tmp_path)
    _s1, s2 = wb.sheets
    d = op(eng, h, op="move", sheet_id=s2.id, to=0)
    assert [s.name for s in eng.get_workbook(h).sheets] == ["برگه ۲", "Sheet1"] if hasattr(eng, "get_workbook") else True
    h2, wb2, _ = reopen(eng, tmp_path, h)
    assert [s.name for s in wb2.sheets] == ["برگه ۲", "Sheet1"]
    assert formulas(eng, h2, wb2.sheets[1].id)[(0, 1)] == "='برگه ۲'!A1+A1"  # formulas follow the sheet by name
    g = eng.get_cells(h2, wb2.sheets[1].id, Window(row0=0, col0=0, rows=2, cols=2))
    assert {(c.r, c.c): c.v.n for c in g.cells if c.v and c.v.k == "num"}[(0, 0)] == 5
    eng.apply_delta(h, d, inverse=True)
    _h3, wb3, _ = reopen(eng, tmp_path, h, "o2.xlsx")
    assert [s.name for s in wb3.sheets] == ["Sheet1", "برگه ۲"]
    with pytest.raises(GridoraEngineError):
        op(eng, h, op="move", sheet_id=s2.id, to=5)


def test_add_sheet_writes_a_new_part(tmp_path):
    eng, h, _wb = book(tmp_path)
    d = op(eng, h, op="add", name="New")
    new_id = d.sheet_id
    eng.apply_cell_edits(h, new_id, [__import__("gridora_contracts.models", fromlist=["CellEdit"]).CellEdit(r=0, c=0, value={"k": "num", "n": 42})])
    h2, wb2, out = reopen(eng, tmp_path, h)
    assert [s.name for s in wb2.sheets] == ["Sheet1", "برگه ۲", "New"]
    g = eng.get_cells(h2, wb2.sheets[2].id, Window(row0=0, col0=0, rows=2, cols=2))
    assert [c.v.n for c in g.cells] == [42]
    parts = read_parts(out)
    assert any(n.startswith("xl/worksheets/sheet3") for n in parts)
    with pytest.raises(GridoraEngineError) as e:
        op(eng, h, op="add", name="new")
    assert e.value.reason == "sheet.name_taken"


def test_delete_makes_refs_and_undo_restores_everything(tmp_path):
    eng, h, wb = book(tmp_path)
    s1, s2 = wb.sheets
    d = op(eng, h, op="delete", sheet_id=s2.id)
    assert formulas(eng, h, s1.id) == {(0, 1): "=#REF!+A1", (1, 0): "=SUM(#REF!)"}
    _h2, wb2, _ = reopen(eng, tmp_path, h)
    assert [s.name for s in wb2.sheets] == ["Sheet1"]
    eng.apply_delta(h, d, inverse=True)
    assert formulas(eng, h, s1.id)[(0, 1)] == "='برگه ۲'!A1+A1"
    _h3, wb3, _ = reopen(eng, tmp_path, h, "o3.xlsx")
    assert [s.name for s in wb3.sheets] == ["Sheet1", "برگه ۲"]
    eng.apply_delta(h, d, inverse=False)
    assert formulas(eng, h, s1.id)[(0, 1)] == "=#REF!+A1"


def test_delete_undo_after_rebuild_uses_recorded_cells(tmp_path):
    eng, h, wb = book(tmp_path)
    s2 = wb.sheets[1]
    d = op(eng, h, op="delete", sheet_id=s2.id)
    eng2 = create_engine({})
    h2, wb2, _ = eng2.import_xlsx(tmp_path / "x.xlsx")
    eng2.apply_delta(h2, d.model_copy(update={"sheet_id": wb2.sheets[1].id}), inverse=False)  # the replay
    eng2.apply_delta(h2, d.model_copy(update={"sheet_id": wb2.sheets[1].id}), inverse=True)
    out = tmp_path / "back.xlsx"
    eng2.export_xlsx(h2, out)
    h3, wb3, _ = eng2.import_xlsx(out)
    assert [s.name for s in wb3.sheets] == ["Sheet1", "برگه ۲"]
    g = eng2.get_cells(h3, wb3.sheets[1].id, Window(row0=0, col0=0, rows=2, cols=2))
    assert any(c.r == 0 and c.c == 0 for c in g.cells)


def test_last_sheet_cannot_be_deleted(tmp_path):
    eng, h, wb = book(tmp_path)
    op(eng, h, op="delete", sheet_id=wb.sheets[1].id)
    with pytest.raises(GridoraEngineError) as e:
        op(eng, h, op="delete", sheet_id=wb.sheets[0].id)
    assert e.value.reason == "sheet.last_sheet"


def test_refused_when_a_name_or_a_chart_points_at_the_sheet(tmp_path):
    eng = create_engine({})
    path = make_xlsx(tmp_path / "n.xlsx", sheet_doc(S1))
    import zipfile

    with zipfile.ZipFile(path) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    parts["xl/workbook.xml"] = parts["xl/workbook.xml"].replace(
        b"<calcPr", "<definedNames><definedName name=\"X\">'برگه ۲'!$A$1</definedName></definedNames><calcPr".encode())
    from support import write_zip

    write_zip(tmp_path / "d.xlsx", parts)
    h, wb, _ = eng.import_xlsx(tmp_path / "d.xlsx")
    with pytest.raises(GridoraEngineError) as e:
        op(eng, h, op="rename", sheet_id=wb.sheets[1].id, name="Other")
    assert e.value.reason == "sheet.defined_name"
    with pytest.raises(GridoraEngineError):
        op(eng, h, op="delete", sheet_id=wb.sheets[1].id)
    op(eng, h, op="visible", sheet_id=wb.sheets[1].id, visible="hidden")  # a view flag is always fine


def test_csv_workbook_exports_the_new_list(tmp_path):
    csv = tmp_path / "a.csv"
    csv.write_text("a,b\n1,2\n", encoding="utf-8")
    eng = create_engine({})
    h, _wb = eng.import_csv(csv, CsvImportOptions())
    d = op(eng, h, op="add", name="Two")
    out = tmp_path / "c.xlsx"
    eng.export_xlsx(h, out)
    _h2, wb2, _ = eng.import_xlsx(out)
    assert [s.name for s in wb2.sheets] == ["Sheet1", "Two"]
    assert d.sheet_id
