"""Custom row heights (contract 0.18.0): read from the file, set, undo, written back."""
from __future__ import annotations

import re
import zipfile

import pytest
from gridora_contracts import RowHeightEngine
from support import make_xlsx, sheet_doc

from gridora_engine import create_engine
from gridora_engine.errors import GridoraEngineError

ROWS = (
    '<row r="1" ht="30" customHeight="1"><c r="A1"><v>1</v></c></row>'
    '<row r="2" ht="15"><c r="A2"><v>2</v></c></row>'          # an automatic height: not a custom one
    '<row r="3" hidden="1" ht="22.5" customHeight="1"><c r="A3"><v>3</v></c></row>'
    '<row r="5"><c r="A5"><v>5</v></c></row>'
)


def book(tmp_path, rows=ROWS):
    eng = create_engine({})
    h, wb, _ = eng.import_xlsx(make_xlsx(tmp_path / "r.xlsx", sheet_doc(rows, "")))
    return eng, h, wb.sheets[0]


def xml(path) -> str:
    with zipfile.ZipFile(path) as z:
        return z.read("xl/worksheets/sheet1.xml").decode()


def row_tag(text: str, n: int) -> str:
    return re.search(rf'<row r="{n}"[^>]*>', text).group(0)  # type: ignore[union-attr]


def test_custom_heights_are_read_automatic_ones_are_not(tmp_path):
    eng, h, s = book(tmp_path)
    assert isinstance(eng, RowHeightEngine)
    assert eng.get_row_heights(h, s.id) == {0: 30.0, 2: 22.5}


def test_set_and_undo(tmp_path):
    eng, h, s = book(tmp_path)
    delta = eng.set_row_heights(h, s.id, [1, 3], 40.0)
    assert delta.what == "row_heights" and delta.rh_before == {0: 30.0, 2: 22.5}
    assert eng.get_row_heights(h, s.id) == {0: 30.0, 1: 40.0, 2: 22.5, 3: 40.0}
    eng.apply_delta(h, delta, inverse=True)
    assert eng.get_row_heights(h, s.id) == {0: 30.0, 2: 22.5}
    eng.apply_delta(h, delta, inverse=False)
    assert eng.get_row_heights(h, s.id)[3] == 40.0
    again = eng.set_row_heights(h, s.id, [0, 2], None)           # back to the default
    assert eng.get_row_heights(h, s.id) == {1: 40.0, 3: 40.0} and again.rh_after == {1: 40.0, 3: 40.0}


def test_bad_heights_and_rows_are_refused_and_change_nothing(tmp_path):
    eng, h, s = book(tmp_path)
    for rows, height, reason in (([0], 2.0, "rowheight.out_of_range"), ([0], 500.0, "rowheight.out_of_range"),
                                 ([-1], 20.0, "rowheight.bad_rows"), ([5000000], 20.0, "rowheight.bad_rows"),
                                 ([0], 30.0, "rowheight.no_change")):
        with pytest.raises(GridoraEngineError) as e:
            eng.set_row_heights(h, s.id, rows, height)
        assert e.value.reason == reason
    assert eng.get_row_heights(h, s.id) == {0: 30.0, 2: 22.5}


def test_export_writes_changes_to_existing_and_new_rows_and_keeps_other_attributes(tmp_path):
    eng, h, s = book(tmp_path)
    eng.set_row_heights(h, s.id, [0], None)        # remove the custom height of row 1
    eng.set_row_heights(h, s.id, [1], 48.5)        # row 2 had an automatic height
    eng.set_row_heights(h, s.id, [3], 18.0)        # row 4 is not in the file at all
    eng.set_row_heights(h, s.id, [2], 60.0)        # row 3 is hidden: it stays hidden
    out = tmp_path / "out.xlsx"
    eng.export_xlsx(h, out)
    text = xml(out)
    assert "ht=" not in row_tag(text, 1) and "customHeight" not in row_tag(text, 1)
    assert 'ht="48.5" customHeight="1"' in row_tag(text, 2)
    assert 'ht="60" customHeight="1"' in row_tag(text, 3) and 'hidden="1"' in row_tag(text, 3)
    assert 'ht="18" customHeight="1"' in row_tag(text, 4)
    assert text.index('<row r="3"') < text.index('<row r="4"') < text.index('<row r="5"')
    back = create_engine({})
    hb, wb, _ = back.import_xlsx(out)
    assert back.get_row_heights(hb, wb.sheets[0].id) == {1: 48.5, 2: 60.0, 3: 18.0}


def test_an_untouched_sheet_is_written_unchanged(tmp_path):
    eng, h, _s = book(tmp_path)
    out = tmp_path / "out.xlsx"
    eng.export_xlsx(h, out)
    assert 'ht="30" customHeight="1"' in xml(out)


def test_a_new_height_moves_with_inserted_rows(tmp_path):
    eng, h, s = book(tmp_path)
    eng.set_row_heights(h, s.id, [1], 40.0)
    eng.apply_structure_change(h, {"type": "axis_shift", "sheet_id": s.id, "axis": "row", "op": "insert", "at": 1, "count": 2})
    assert eng.get_row_heights(h, s.id)[3] == 40.0
    out = tmp_path / "moved.xlsx"
    eng.export_xlsx(h, out)
    h2, wb2, _ = eng.import_xlsx(out)
    assert eng.get_row_heights(h2, wb2.sheets[0].id)[3] == 40.0
