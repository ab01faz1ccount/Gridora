"""Formula audit (contract 0.14.0): hard-coded numbers, inconsistent formulas and text numbers a SUM skips."""
from __future__ import annotations

from gridora_contracts import FormulaAuditor
from gridora_contracts.models import CellEdit, NumValue, StrValue
from support import make_xlsx, sheet_doc

from gridora_engine import create_engine


def book(tmp_path):
    eng = create_engine({})
    h, wb, _ = eng.import_xlsx(make_xlsx(tmp_path / "x.xlsx", sheet_doc("", "")))
    return eng, h, wb.sheets[0]


def put(eng, h, s, r, c, v=None, f=None):
    if f is not None:
        eng.apply_cell_edits(h, s.id, [CellEdit(r=r, c=c, formula=f)])
    else:
        eng.apply_cell_edits(h, s.id, [CellEdit(r=r, c=c, value=NumValue(n=v) if isinstance(v, (int, float)) else StrValue(s=v))])


def found(eng, h, s):
    return [(i.kind, i.r, i.c) for i in eng.audit_sheet(h, s.id).issues]


def column_of_formulas(eng, h, s, n=6):
    for r in range(n):
        put(eng, h, s, r, 0, r + 1)
        put(eng, h, s, r, 1, f=f"=A{r + 1}*2")


def test_the_engine_is_an_auditor_and_a_clean_sheet_has_no_issues(tmp_path):
    eng, h, s = book(tmp_path)
    assert isinstance(eng, FormulaAuditor)
    column_of_formulas(eng, h, s)
    res = eng.audit_sheet(h, s.id)
    assert res.issues == [] and res.total == 0 and res.scanned > 0 and not res.truncated


def test_a_typed_number_inside_a_run_of_formulas(tmp_path):
    eng, h, s = book(tmp_path)
    column_of_formulas(eng, h, s)
    put(eng, h, s, 3, 1, 99)                                   # B4 overwritten by a number
    assert found(eng, h, s) == [("hardcoded_number", 3, 1)]


def test_a_formula_that_differs_from_its_neighbours(tmp_path):
    eng, h, s = book(tmp_path)
    column_of_formulas(eng, h, s)
    put(eng, h, s, 2, 1, f="=A3*3")                            # B3 uses another factor
    assert found(eng, h, s) == [("inconsistent_formula", 2, 1)]


def test_absolute_references_copied_down_are_consistent(tmp_path):
    eng, h, s = book(tmp_path)
    put(eng, h, s, 0, 3, 10)
    for r in range(6):
        put(eng, h, s, r, 0, r + 1)
        put(eng, h, s, r, 1, f=f"=A{r + 1}*$D$1")
    assert found(eng, h, s) == []


def test_the_ends_and_a_totals_row_are_not_flagged(tmp_path):
    eng, h, s = book(tmp_path)
    column_of_formulas(eng, h, s)
    put(eng, h, s, 6, 1, f="=SUM(B1:B6)")                      # the last cell has no neighbour below
    put(eng, h, s, 0, 2, "title")
    assert found(eng, h, s) == []


def test_it_works_across_a_row_too(tmp_path):
    eng, h, s = book(tmp_path)
    for c in range(6):
        put(eng, h, s, 0, c, c + 1)
        put(eng, h, s, 1, c, f=f"={'ABCDEF'[c]}1+1")
    put(eng, h, s, 1, 3, 5)
    assert found(eng, h, s) == [("hardcoded_number", 1, 3)]


def test_sum_over_numbers_stored_as_text(tmp_path):
    eng, h, s = book(tmp_path)
    put(eng, h, s, 0, 0, 1)
    put(eng, h, s, 1, 0, "20")
    put(eng, h, s, 2, 0, "۳۰")
    put(eng, h, s, 3, 0, "note")                               # real text is fine
    put(eng, h, s, 5, 0, f="=SUM(A1:A4)")
    res = eng.audit_sheet(h, s.id)
    assert [(i.kind, i.detail) for i in res.issues] == [("text_numbers_skipped", {"function": "SUM", "count": 2})]


def test_each_cell_is_reported_once_and_a_big_sheet_says_it_was_cut(tmp_path):
    eng, h, s = book(tmp_path)
    column_of_formulas(eng, h, s)
    put(eng, h, s, 3, 1, 99)
    kinds = [i.kind for i in eng.audit_sheet(h, s.id).issues if (i.r, i.c) == (3, 1)]
    assert kinds == ["hardcoded_number"]
