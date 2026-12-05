"""Merged cells (contract 0.11.0): read the ranges, plan an unmerge, drop them and write the file without them."""
from __future__ import annotations

import zipfile

import pytest
from gridora_contracts import MergeEngine
from gridora_contracts.models import CellEdit, NumValue, Range, StrValue
from support import NS, make_xlsx, sheet_doc

from gridora_engine import create_engine
from gridora_engine.errors import GridoraEngineError

ROWS = (
    '<row r="1"><c r="A1" t="inlineStr"><is><t>North</t></is></c><c r="B1"><v>1</v></c></row>'
    '<row r="2"><c r="B2"><v>2</v></c></row>'
    '<row r="3"><c r="A3" t="inlineStr"><is><t>South</t></is></c><c r="B3"><v>3</v></c></row>'
    '<row r="4"><c r="B4"><v>4</v></c></row>'
    '<row r="5"><c r="D5"><v>9</v></c></row>'
)
MERGES = ('<mergeCells count="3"><mergeCell ref="A1:A2"/><mergeCell ref="A3:A4"/><mergeCell ref="D1:E1"/></mergeCells>'
          '<pageMargins left="0.7" right="0.7" top="0.75" bottom="0.75" header="0.3" footer="0.3"/>')


def book(tmp_path, merges=MERGES):
    eng = create_engine({})
    h, wb, _ = eng.import_xlsx(make_xlsx(tmp_path / "m.xlsx", sheet_doc(ROWS, merges)))
    return eng, h, wb.sheets[0]


def sheet_xml(path) -> str:
    with zipfile.ZipFile(path) as z:
        return z.read("xl/worksheets/sheet1.xml").decode()


def test_the_engine_reads_every_merged_range(tmp_path):
    eng, h, s = book(tmp_path)
    assert isinstance(eng, MergeEngine)
    got = [(m.r0, m.c0, m.r1, m.c1) for m in eng.get_merges(h, s.id)]
    assert got == [(0, 0, 1, 0), (0, 3, 0, 4), (2, 0, 3, 0)]  # top to bottom, left to right
    eng2, h2, s2 = book(tmp_path, merges="")
    assert eng2.get_merges(h2, s2.id) == []


def test_the_plan_copies_the_top_left_value_into_the_covered_cells(tmp_path):
    eng, h, s = book(tmp_path)
    plan = eng.unmerge_plan(h, s.id, None, True)
    assert len(plan.merges) == 3
    by = {(e.r, e.c): e.value for e in plan.edits}
    assert by[(1, 0)] == StrValue(s="North") and by[(3, 0)] == StrValue(s="South")
    assert (0, 4) not in by  # the top-left of D1:E1 is empty: nothing to copy
    assert eng.unmerge_plan(h, s.id, None, False).edits == []
    only_first = eng.unmerge_plan(h, s.id, [Range(sheet_id=s.id, r0=0, c0=0, r1=0, c1=0)], True)
    assert len(only_first.merges) == 1 and [(e.r, e.c) for e in only_first.edits] == [(1, 0)]


def test_dropping_merges_rewrites_the_file_without_them_and_keeps_the_rest(tmp_path):
    eng, h, s = book(tmp_path)
    delta = eng.unmerge(h, s.id, None, True)
    assert len(delta.merges_removed) == 3 and len(delta.after) == 2
    assert eng.get_merges(h, s.id) == []
    out = tmp_path / "out.xlsx"
    eng.export_xlsx(h, out)
    xml = sheet_xml(out)
    assert "<mergeCell" not in xml and "<pageMargins" in xml and xml.index("<sheetData>") < xml.index("<pageMargins")
    back = create_engine({})
    hb, wb, _ = back.import_xlsx(out)
    assert back.get_merges(hb, wb.sheets[0].id) == []
    from support import read_window

    cells = {k: c.v for k, c in read_window(back, hb, wb.sheets[0]).items()}
    assert cells[(1, 0)] == StrValue(s="North") and cells[(3, 0)] == StrValue(s="South") and cells[(1, 1)] == NumValue(n=2)


def test_dropping_only_some_keeps_the_others_in_the_file(tmp_path):
    eng, h, s = book(tmp_path)
    delta = eng.unmerge(h, s.id, [Range(sheet_id=s.id, r0=0, c0=0, r1=0, c1=0)], False)
    assert delta.merges_removed == [(0, 0, 1, 0)] and delta.after == []
    out = tmp_path / "out.xlsx"
    eng.export_xlsx(h, out)
    xml = sheet_xml(out)
    assert 'count="2"' in xml and 'ref="A3:A4"' in xml and 'ref="D1:E1"' in xml and 'ref="A1:A2"' not in xml


def test_an_untouched_sheet_still_exports_its_merges_byte_for_byte(tmp_path):
    eng, h, s = book(tmp_path)
    eng.apply_cell_edits(h, s.id, [CellEdit(r=4, c=3, value=NumValue(n=10))])
    out = tmp_path / "out.xlsx"
    eng.export_xlsx(h, out)
    assert MERGES.split("<pageMargins")[0] in sheet_xml(out)


def test_rows_cannot_be_inserted_right_after_removing_merges_until_saved(tmp_path):
    from test_structure import shift

    eng, h, s = book(tmp_path)
    eng.unmerge(h, s.id, None, False)
    with pytest.raises(GridoraEngineError) as e:
        shift(eng, h, s.id, "row", "insert", 0, 1)
    assert e.value.reason == "structure.unsupported_feature"


def test_undo_and_redo_bring_the_merges_and_the_empty_cells_back(tmp_path):
    eng, h, s = book(tmp_path)
    delta = eng.unmerge(h, s.id, None, True)
    eng.apply_delta(h, delta, inverse=True)
    assert [(m.r0, m.c0, m.r1, m.c1) for m in eng.get_merges(h, s.id)] == [(0, 0, 1, 0), (0, 3, 0, 4), (2, 0, 3, 0)]
    from support import read_window

    assert (1, 0) not in {k for k, c in read_window(eng, h, s).items() if c.v is not None and c.r == 1 and c.c == 0}
    out = tmp_path / "again.xlsx"
    eng.export_xlsx(h, out)
    assert sheet_xml(out).count("<mergeCell ") == 3
    eng.apply_delta(h, delta, inverse=False)
    assert eng.get_merges(h, s.id) == []


def test_unknown_sheet(tmp_path):
    eng, h, _s = book(tmp_path)
    with pytest.raises(GridoraEngineError):
        eng.get_merges(h, "nope")
    assert NS  # keep the shared import used
