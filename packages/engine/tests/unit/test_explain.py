"""Cell explanation (contract 0.10.0): the likely reasons behind an error, from the formula and what it reads."""
from __future__ import annotations

from gridora_contracts import FormulaExplainer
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
        value = NumValue(n=v) if isinstance(v, (int, float)) else StrValue(s=v)
        eng.apply_cell_edits(h, s.id, [CellEdit(r=r, c=c, value=value)])


def kinds(eng, h, s, r, c):
    return [x.kind for x in eng.explain_cell(h, s.id, r, c).causes]


def test_the_engine_is_an_explainer(tmp_path):
    eng, _h, _s = book(tmp_path)
    assert isinstance(eng, FormulaExplainer)


def test_functions_and_references_of_a_working_formula(tmp_path):
    eng, h, s = book(tmp_path)
    for i, n in enumerate((1, 2, 3)):
        put(eng, h, s, i, 0, n)
    put(eng, h, s, 0, 2, f="=SUM(A1:A3)+A1")
    ex = eng.explain_cell(h, s.id, 0, 2)
    assert ex.error is None and ex.causes == [] and ex.functions == ["SUM"]
    rng = next(r for r in ex.references if r.cells == 3)
    assert (rng.numbers, rng.blanks, rng.errors) == (3, 0, 0)
    single = next(r for r in ex.references if r.cells == 1)
    assert single.value == NumValue(n=1)


def test_division_by_an_empty_or_zero_cell(tmp_path):
    eng, h, s = book(tmp_path)
    put(eng, h, s, 0, 0, 10)
    put(eng, h, s, 0, 2, f="=A1/B1")
    assert kinds(eng, h, s, 0, 2) == ["div_blank"]
    put(eng, h, s, 0, 1, 0)
    assert kinds(eng, h, s, 0, 2) == ["div_zero"]


def test_text_that_looks_like_a_number(tmp_path):
    eng, h, s = book(tmp_path)
    put(eng, h, s, 0, 0, "12 000")
    put(eng, h, s, 0, 2, f="=A1*2")
    ex = eng.explain_cell(h, s.id, 0, 2)
    assert [(x.kind, x.detail["why"]) for x in ex.causes] == [("text_number", "spaces")]
    put(eng, h, s, 1, 0, "۱۲")
    put(eng, h, s, 1, 2, f="=A2+1")
    assert [x.detail.get("why") for x in eng.explain_cell(h, s.id, 1, 2).causes] in (["digits"], [])
    put(eng, h, s, 2, 0, "abc")
    put(eng, h, s, 2, 2, f="=A3+1")
    assert kinds(eng, h, s, 2, 2) == ["text_in_math"]


def test_lookup_that_fails_for_a_reason_a_person_can_fix(tmp_path):
    eng, h, s = book(tmp_path)
    for i, name in enumerate(("علی", "سارا", "رضا")):
        put(eng, h, s, i, 3, name)
        put(eng, h, s, i, 4, i + 1)
    put(eng, h, s, 0, 0, "سارا ")                      # trailing space
    put(eng, h, s, 0, 1, f="=VLOOKUP(A1,D1:E3,2,FALSE)")
    assert kinds(eng, h, s, 0, 1) == ["lookup_space"]
    put(eng, h, s, 1, 0, "سارا".replace("ا", "ا"))     # same spelling, found: no error, no cause
    put(eng, h, s, 1, 1, f="=VLOOKUP(A2,D1:E3,2,FALSE)")
    assert kinds(eng, h, s, 1, 1) == []
    put(eng, h, s, 2, 0, "مریم")
    put(eng, h, s, 2, 1, f="=VLOOKUP(A3,D1:E3,2,FALSE)")
    assert kinds(eng, h, s, 2, 1) == ["lookup_missing"]


def test_lookup_text_number_and_arabic_letters(tmp_path):
    eng, h, s = book(tmp_path)
    for i, code in enumerate((101, 102, 103)):
        put(eng, h, s, i, 3, code)
        put(eng, h, s, i, 4, f"item{i}")
    put(eng, h, s, 0, 0, "102")                         # text, the table has the number
    put(eng, h, s, 0, 1, f="=VLOOKUP(A1,D1:E3,2,FALSE)")
    assert kinds(eng, h, s, 0, 1) == ["lookup_type"]
    for i, name in enumerate(("علی", "رضا")):
        put(eng, h, s, i, 6, name)
    put(eng, h, s, 3, 0, "عل" + "\u064a")               # Arabic yeh
    put(eng, h, s, 3, 1, f="=MATCH(A4,G1:G2,0)")
    assert kinds(eng, h, s, 3, 1) == ["lookup_variant"]


def test_an_error_that_comes_from_another_cell_points_at_where_it_started(tmp_path):
    eng, h, s = book(tmp_path)
    put(eng, h, s, 0, 0, 1)
    put(eng, h, s, 0, 1, f="=A1/C1")      # B1: #DIV/0!
    put(eng, h, s, 0, 3, f="=B1+1")       # D1: reads the error
    put(eng, h, s, 0, 4, f="=D1*2")       # E1: reads D1
    ex = eng.explain_cell(h, s.id, 0, 4)
    assert [x.kind for x in ex.causes] == ["from_cell"]
    assert (ex.causes[0].r, ex.causes[0].c) == (0, 1)  # the cell that started it, not the one next to us


def test_unknown_function_and_name(tmp_path):
    eng, h, s = book(tmp_path)
    put(eng, h, s, 0, 0, f="=SUMM(1,2)")
    ex = eng.explain_cell(h, s.id, 0, 0)
    assert [(x.kind, x.detail["function"]) for x in ex.causes] == [("unknown_function", "SUMM")]
    put(eng, h, s, 1, 0, f="=Total+1")
    assert kinds(eng, h, s, 1, 0) == ["unknown_name"]


def test_plain_and_missing_cells_are_fine(tmp_path):
    eng, h, s = book(tmp_path)
    ex = eng.explain_cell(h, s.id, 5, 5)
    assert ex.formula is None and ex.causes == [] and ex.functions == []
    put(eng, h, s, 0, 0, 3)
    assert eng.explain_cell(h, s.id, 0, 0).value == NumValue(n=3)
