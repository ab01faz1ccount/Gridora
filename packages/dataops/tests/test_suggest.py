"""Rule based suggestions (contract 0.9.0): each rule has a case that must fire and a case that must not, every
suggestion validates and would change something, the answer is deterministic and carries no cell values."""
from __future__ import annotations

import polars as pl
from fakes import FakeExecContext, num, txt
from gridora_contracts import Suggester
from gridora_contracts.models import Operation, SheetRangeTarget, SuggestionRequest

from gridora_dataops import DataOpsExecutor
from gridora_dataops.suggest import suggest_frame


def rules(frame: pl.DataFrame, selected: list[str] | None = None, limit: int = 20) -> list[str]:
    return [s.rule for s in suggest_frame(frame, selected, limit)[0]]


def test_duplicates_fire_and_do_not() -> None:
    assert "duplicates" in rules(pl.DataFrame({"a": ["x", "x", "y"], "b": [1, 1, 2]}))
    assert "duplicates" not in rules(pl.DataFrame({"a": ["x", "y"], "b": [1, 2]}))
    # one key-like selected column: a repeated id is not "the same row twice"
    assert "duplicates" not in rules(pl.DataFrame({"کد": ["1", "1", "2"]}), ["کد"])


def test_spaces_arabic_letters_and_digits() -> None:
    f = pl.DataFrame({"n": ["\u0639\u0644\u064a ", "رضا  احمدی", "سارا"], "m": ["۱۲۳", "123", "٣٤٥"]})
    r = rules(f)
    assert {"spaces", "arabic_letters", "mixed_digits"} <= set(r)
    clean = pl.DataFrame({"n": ["علی", "سارا"], "m": ["۱", "۲"]})
    assert not {"spaces", "arabic_letters", "mixed_digits"} & set(rules(clean))


def test_mixed_digits_picks_the_majority_script() -> None:
    f = pl.DataFrame({"m": ["۱۲", "۳۴", "۵۶", "78"]})
    s = next(x for x in suggest_frame(f, None, 10)[0] if x.rule == "mixed_digits")
    assert s.params["digits"] == "to_persian"


def test_numbers_as_text_with_guard_for_ids() -> None:
    f = pl.DataFrame({"amount": ["1", "2", "3", "4"], "کد ملی": ["0012345678", "0023456789", "0034567890", "0045678901"]})
    s = {x.columns[0]: x for x in suggest_frame(f, None, 10)[0] if x.rule == "numbers_as_text"}
    assert s["amount"].params["to"] == "int64"
    assert "کد ملی" not in s  # an identifier keeps its leading zeros
    assert suggest_frame(pl.DataFrame({"x": ["1.5", "2", "3"]}), None, 5)[0][0].params["to"] == "float64"
    assert "numbers_as_text" not in rules(pl.DataFrame({"x": ["a", "b", "1"]}))


def test_dates_as_text_and_jalali_text() -> None:
    gregorian = pl.DataFrame({"d": ["2026-11-14", "2026-11-15", "2026-11-16"]})
    jalali = pl.DataFrame({"d": ["1405/08/23", "1405/08/24", "1405/08/25"]})
    assert "dates_as_text" in rules(gregorian) and "jalali_dates" not in rules(gregorian)
    assert "jalali_dates" in rules(jalali)
    assert "dates_as_text" not in rules(jalali)  # a Jalali date is never stored as a Gregorian year


def test_fill_down_only_for_grouping_columns() -> None:
    grouped = pl.DataFrame({"region": ["north", None, None, "south", None, None, None, "east", None, None]})
    assert "fill_down" in rules(grouped)
    scattered = pl.DataFrame({"note": ["a", "b", None, "c", "d", None, "e", "f", "g", "h"]})
    assert "fill_down" not in rules(scattered)


def test_delimited_not_for_numbers_or_sentences() -> None:
    tags = pl.DataFrame({"t": ["a,b", "c,d,e", "f,g", "h,i"]})
    assert "delimited" in rules(tags)
    assert "delimited" not in rules(pl.DataFrame({"t": ["1,234", "2,500", "3,100"]}))
    assert "delimited" not in rules(pl.DataFrame({"t": ["one two three four five six seven, eight"] * 4}))


def test_name_parts() -> None:
    assert "name_parts" in rules(pl.DataFrame({"نام": ["علی"], "نام خانوادگی": ["رضایی"]}))
    assert "name_parts" not in rules(pl.DataFrame({"نام": ["علی"], "شهر": ["تهران"]}))


def test_ranking_is_deterministic_and_selection_matters() -> None:
    f = pl.DataFrame({"a": ["x ", "y"], "b": ["۱", "1"], "c": ["u ", "v"]})
    assert suggest_frame(f, None, 10)[0] == suggest_frame(f, None, 10)[0]
    sel = suggest_frame(f, ["a"], 10)[0]
    other = suggest_frame(f, None, 10)[0]
    assert sel and other
    assert all(not isinstance(v, str) or v == "" or len(v) < 40 for s in other for v in s.evidence.values())  # counts only


def test_large_source_is_sampled_and_counts_scaled() -> None:
    f = pl.DataFrame({"a": ["x "] * 150_000})
    found, rows, sampled = suggest_frame(f, None, 5)
    assert sampled and rows == 150_000
    s = next(x for x in found if x.rule == "spaces")
    assert s.evidence["n"] == 150_000


# ------------------------------------------------------------ through the executor
def sheet(rows: list[list]) -> tuple[FakeExecContext, SheetRangeTarget]:
    ctx = FakeExecContext()
    ctx.fill(rows)
    return ctx, SheetRangeTarget(range=ctx.rng(0, 0, len(rows) - 1, len(rows[0]) - 1))


def test_executor_is_a_suggester_and_every_suggestion_validates() -> None:
    ex = DataOpsExecutor()
    assert isinstance(ex, Suggester)
    ctx, tgt = sheet([[txt("name"), txt("amount"), txt("day")],
                      [txt("\u0639\u0644\u064a "), txt("10"), txt("1405/08/01")],
                      [txt("\u0639\u0644\u064a "), txt("10"), txt("1405/08/01")],
                      [txt("رضا"), txt("20"), txt("1405/08/02")]])
    res = ex.suggest(SuggestionRequest(source=tgt), ctx)
    assert res.rows == 3 and res.suggestions
    rules_found = {s.rule for s in res.suggestions}
    assert {"duplicates", "arabic_letters", "numbers_as_text", "jalali_dates"} <= rules_found
    before = ctx.snapshot()
    for s in res.suggestions:
        op = Operation(type=s.operation, target=tgt, params=s.params)
        assert ex.validate(op, ctx) == []
        assert not ex.preview_with_effect(op, ctx, 3)[1].no_change
    assert ctx.snapshot() == before  # nothing was applied


def test_executor_clean_data_gives_nothing_and_limit_applies() -> None:
    ex = DataOpsExecutor()
    ctx, tgt = sheet([[txt("name"), txt("score")], [txt("علی"), num(1)], [txt("سارا"), num(2)]])
    assert ex.suggest(SuggestionRequest(source=tgt), ctx).suggestions == []
    ctx2, tgt2 = sheet([[txt("a"), txt("b"), txt("c")]] + [[txt("x "), txt("1"), txt("\u0639\u0644\u064a")], [txt("x "), txt("1"), txt("\u0639\u0644\u064a")]])
    assert len(ex.suggest(SuggestionRequest(source=tgt2, limit=2), ctx2).suggestions) <= 2


def test_selected_columns_limit_the_look() -> None:
    ex = DataOpsExecutor()
    ctx, tgt = sheet([[txt("a"), txt("b")], [txt("x "), txt("1")], [txt("y"), txt("2")]])
    res = ex.suggest(SuggestionRequest(source=tgt, columns=["b"]), ctx)
    assert all(s.rule != "spaces" for s in res.suggestions)  # column a was not asked about


def test_similar_spelling_finds_a_rare_one_letter_variant() -> None:
    usual = ["محمدرضا کریمی"] * 8 + ["سارا احمدی"] * 5
    f = pl.DataFrame({"n": usual + ["محمدرضا کریمي"]})  # one stray Arabic yeh, once
    found = [s for s in suggest_frame(f, None, 10)[0] if s.rule == "similar_spelling"]
    assert found and found[0].params["replace"] == "محمدرضا کریمی" and found[0].params["find"] == "محمدرضا کریمي"
    assert found[0].operation == "find_replace" and found[0].evidence["n"] == 1


def test_similar_spelling_guards() -> None:
    # two real, equally common short names one letter apart stay alone
    assert "similar_spelling" not in rules(pl.DataFrame({"n": ["رضا"] * 5 + ["رضی"] * 5 + ["سارا"] * 5}))
    # numbered things are different things
    assert "similar_spelling" not in rules(pl.DataFrame({"n": ["Room 101"] * 9 + ["Room 102"] * 1 + ["Hall"] * 4}))
    # equally common long spellings are not a typo
    assert "similar_spelling" not in rules(pl.DataFrame({"n": ["Alexandra"] * 4 + ["Alexandre"] * 4 + ["Bernard"] * 4}))
