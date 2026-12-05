"""Data operations on messy, realistic data: Persian/English text, Arabic letter variants, mixed digit scripts,
numbers and dates stored as text, null keys, duplicate keys, huge ids. Each assertion is a concrete value."""
from __future__ import annotations

import datetime as dt
from typing import Any

import polars as pl
import pytest

from gridora_dataops.errors import DataOpsError
from gridora_dataops.registry import default_registry
from gridora_dataops.spec import PlanEnv

REG = default_registry()


def run(op: str, df: pl.DataFrame, extra: pl.DataFrame | None = None, **params: Any) -> tuple[list[dict[str, Any]], list[str]]:
    spec = REG.get(op)
    assert spec is not None
    p = spec.Params.model_validate(params)
    out = spec.plan(df, p, PlanEnv(has_header=True, column_names=df.columns, extra_frames=[extra] if extra is not None else []))
    return out.frame.to_dicts(), [w.code for w in out.warnings]


def fails(op: str, df: pl.DataFrame, extra: pl.DataFrame | None = None, **params: Any) -> DataOpsError:
    with pytest.raises(DataOpsError) as e:
        run(op, df, extra, **params)
    return e.value


# ------------------------------------------------------------------------------------------------ join
def test_join_keeps_long_integer_ids_apart_instead_of_merging_them_as_floats() -> None:
    left = pl.DataFrame({"id": [9007199254740993, 9007199254740992, 5], "v": ["a", "b", "c"]})  # 2^53 + 1, 2^53
    right = pl.DataFrame({"id": [9007199254740992], "w": ["X"]})
    rows, _ = run("join", left, right, how="left", left_on=["id"], right_on=["id"])
    assert [(r["v"], r["w"]) for r in rows] == [("a", None), ("b", "X"), ("c", None)]  # used to give "a" the X too


def test_join_integer_against_decimal_keys_warns_when_precision_cannot_be_kept() -> None:
    rows, warns = run("join", pl.DataFrame({"k": [2**60, 1]}), pl.DataFrame({"k": [1.0]}), how="left", left_on=["k"], right_on=["k"])
    assert len(rows) == 2 and warns == ["join_key_precision", "join_unmatched"]
    assert run("join", pl.DataFrame({"k": [1, 2]}), pl.DataFrame({"k": [1.0]}), how="inner", left_on=["k"], right_on=["k"]) == (
        [{"k": 1}], ["join_unmatched"])  # the 2 had no partner: said, not silent


def test_join_text_keys_can_ignore_spaces_case_and_arabic_letter_variants() -> None:
    left = pl.DataFrame({"city": ["Tehran ", " tehran", "Karaj", "كرج", None]})
    right = pl.DataFrame({"city": ["tehran", "Karaj", "کرج", None], "p": [1, 2, 3, 4]})
    strict, _ = run("join", left, right, how="left", left_on=["city"], right_on=["city"])
    assert [r["p"] for r in strict] == [None, None, 2, None, None]
    loose, _ = run("join", left, right, how="left", left_on=["city"], right_on=["city"], trim=True,
                   case_sensitive=False, ignore_variants=True)
    # the left keys keep their original spelling; a null key never matches a null key
    assert [(r["city"], r["p"]) for r in loose] == [("Tehran ", 1), (" tehran", 1), ("Karaj", 2), ("كرج", 3), (None, None)]


def test_join_null_duplicate_and_unmatched_keys() -> None:
    left = pl.DataFrame({"k": [1, None, 2, 2], "x": list("abcd")})
    right = pl.DataFrame({"k": [None, 2, 2, 3], "y": list("wxyz")})
    rows, _ = run("join", left, right, how="full", left_on=["k"], right_on=["k"])
    got = sorted((r["k"] if r["k"] is not None else -1, r["x"] or "-", r["y"] or "-") for r in rows)
    assert got == sorted([(1, "a", "-"), (-1, "b", "-"), (2, "c", "x"), (2, "c", "y"), (2, "d", "x"), (2, "d", "y"),
                          (-1, "-", "w"), (3, "-", "z")])  # 2 x 2 matches multiply; null keys stay unmatched on both sides
    assert len(run("join", left, right, how="inner", left_on=["k"], right_on=["k"])[0]) == 4


def test_join_refuses_a_suffix_that_would_create_a_duplicate_column_instead_of_crashing() -> None:
    e = fails("join", pl.DataFrame({"k": [1], "a": [1], "a_right": [2]}), pl.DataFrame({"k": [1], "a": [9]}),
              how="inner", left_on=["k"], right_on=["k"])
    assert (e.code, e.errors[0].path) == ("invalid_param", "/params/suffix")
    ok, _ = run("join", pl.DataFrame({"k": [1], "a": [1], "a_right": [2]}), pl.DataFrame({"k": [1], "a": [9]}),
                how="inner", left_on=["k"], right_on=["k"], suffix="_2")
    assert ok == [{"k": 1, "a": 1, "a_right": 2, "a_2": 9}]


# ------------------------------------------------------------------------------------------------ pivot / fill
def test_pivot_value_named_like_an_index_column_gets_a_unique_name() -> None:
    rows, _ = run("pivot", pl.DataFrame({"r": [1, 2], "c": ["r", "r"], "v": [1, 2]}), index=["r"], columns="c", values="v", fn="sum")
    assert rows == [{"r": 1, "r_2": 1}, {"r": 2, "r_2": 2}]
    rows, _ = run("pivot", pl.DataFrame({"r": [1], "s": ["q"], "c": ["s"], "v": [5]}), index=["r", "s"], columns="c", values="v", fn="count")
    assert rows == [{"r": 1, "s": "q", "s_2": 1}]


def test_pivot_sum_keeps_missing_combinations_empty_and_null_categories_visible() -> None:
    df = pl.DataFrame({"r": ["a", "a", "b", "b", None], "c": ["x", "y", "x", "x", None], "v": [1.0, 2.0, 3.0, 4.0, 5.0]})
    rows, _ = run("pivot", df, index=["r"], columns="c", values="v", fn="sum")
    assert rows == [{"r": "a", "x": 1.0, "y": 2.0, "(خالی)": None}, {"r": "b", "x": 7.0, "y": None, "(خالی)": None},
                    {"r": None, "x": None, "y": None, "(خالی)": 5.0}]


def test_fill_constant_on_all_columns_skips_the_ones_it_does_not_fit_and_says_so() -> None:
    df = pl.DataFrame({"a": ["x", "  ", None], "n": [1.0, None, 3.0], "b": [True, None, False]})
    rows, warns = run("fill", df, mode="constant", value=0)
    assert rows == [{"a": "x", "n": 1.0, "b": True}, {"a": "  ", "n": 0.0, "b": None}, {"a": None, "n": 3.0, "b": False}]
    assert warns == ["fill_skipped_columns"]


def test_fill_constant_on_a_chosen_column_that_cannot_take_it_names_the_column() -> None:
    e = fails("fill", pl.DataFrame({"a": ["x"], "n": [1.0]}), columns=["a", "n"], mode="constant", value="s")
    assert e.code == "type_mismatch" and "'n'" in e.message
    assert fails("fill", pl.DataFrame({"a": ["x"]}), mode="constant", value=1).errors[0].path == "/params/value"
    assert fails("fill", pl.DataFrame({"a": ["x"]}), mode="constant").errors[0].path == "/params/value"


def test_fill_down_treats_blank_text_as_empty_and_never_touches_filled_cells() -> None:
    rows, _ = run("fill", pl.DataFrame({"a": ["x", "  ", None, "y", ""]}), mode="down")
    assert [r["a"] for r in rows] == ["x", "x", "x", "y", "y"]


# ------------------------------------------------------------------------------------------------ change_type
def test_text_dates_that_are_really_jalali_are_never_stored_as_the_year_1403() -> None:
    df = pl.DataFrame({"d": ["2024-03-15", "۱۴۰۳/۰۱/۰۱", "1403-1-1", "2024/3/5", "2024-02-30", "", None]})
    rows, warns = run("change_type", df, column="d", to="date", on_error="null")
    assert [r["d"] for r in rows] == [dt.date(2024, 3, 15), None, None, dt.date(2024, 3, 5), None, None, None]
    assert warns == ["values_set_to_null", "dates_look_jalali"]
    e = fails("change_type", df, column="d", to="date", on_error="fail")
    assert e.code == "type_mismatch" and "2 look like Jalali dates" in (e.errors[0].hint or "")
    # the explicit, correct route reads them
    fixed, _ = run("convert_calendar", pl.DataFrame({"d": ["۱۴۰۳/۰۱/۰۱", "1403-1-1"]}), column="d", direction="from_jalali")
    assert [r["d"] for r in fixed] == [dt.date(2024, 3, 20), dt.date(2024, 3, 20)]


def test_numbers_become_text_the_way_a_person_reads_them() -> None:
    df = pl.DataFrame({"x": [0.1 + 0.2, 1e20, 2.5, 3.0, None, -4.0], "id": [1234567890123456, 6037991234567890, 5, 0, 1, 2]})
    assert [r["x"] for r in run("change_type", df, column="x", to="string")[0]] == ["0.3", "1e+20", "2.5", "3", None, "-4"]
    assert [r["id"] for r in run("change_type", df, column="id", to="string")[0]][:3] == ["1234567890123456", "6037991234567890", "5"]


def test_an_empty_boolean_cell_stays_empty_as_text() -> None:
    assert [r["b"] for r in run("change_type", pl.DataFrame({"b": [True, None, False]}), column="b", to="string")[0]] == ["true", None, "false"]


def test_text_numbers_in_every_script_and_the_ones_that_are_not_numbers() -> None:
    df = pl.DataFrame({"s": ["12", "۱۲٬۳۴۵", "1.5", "٣٫٥", "abc", "", "  7 ", "12 345", None, "$12"]})
    rows, warns = run("change_type", df, column="s", to="float64", on_error="null")
    assert [r["s"] for r in rows] == [12.0, 12345.0, 1.5, 3.5, None, None, 7.0, 12345.0, None, None]
    assert warns == ["values_set_to_null"]  # "abc" and "$12"; "" and null are empty, not errors
    assert fails("change_type", df, column="s", to="int64", on_error="fail").code == "type_mismatch"


# ------------------------------------------------------------------------------------------------ clean / dedupe / replace / split / sort
def test_cleaning_then_deduplicating_names_with_spaces_case_and_letter_variants() -> None:
    names = pl.DataFrame({"n": ["  علي   رضا ", "علی رضا", "Ali  Reza", "ali reza", None, None, "\tعلی\u00a0رضا"], "v": range(7)})
    cleaned, _ = run("clean_text", names, columns=["n"], arabic_letters_to_persian=True)
    assert [r["n"] for r in cleaned] == ["علی رضا", "علی رضا", "Ali Reza", "ali reza", None, None, "علی رضا"]
    deduped, _ = run("remove_duplicates", pl.DataFrame(cleaned), columns=["n"])
    # three spellings of the first name collapse; Ali/ali too (case-insensitive by default); empty cells count as one
    assert [(r["n"], r["v"]) for r in deduped] == [("علی رضا", 0), ("Ali Reza", 2), (None, 4)]


def test_dedupe_does_not_trim_by_itself_so_clean_first() -> None:
    rows, _ = run("remove_duplicates", pl.DataFrame({"n": ["علی", "علی ", "علي"]}), columns=["n"])
    assert len(rows) == 3
    assert len(run("remove_duplicates", pl.DataFrame({"n": ["علی", "علی ", "علي"]}), columns=["n"], ignore_variants=True)[0]) == 2


def test_find_replace_whole_or_part_case_variants_and_dollar_signs() -> None:
    df = pl.DataFrame({"t": ["Price: $5", "price", "كتاب", "کتاب‌ها", None, "5"]})
    first = run("find_replace", df, find="$5", replace="$$ 6")[0][0]["t"]
    assert first == "Price: $$ 6"  # "$" is text, in the needle and in the replacement
    assert [r["t"] for r in run("find_replace", df, find="price", replace="X", match="whole")[0]] == ["Price: $5", "X", "كتاب", "کتاب‌ها", None, "5"]
    assert [r["t"] for r in run("find_replace", df, find="کتاب", replace="Book", ignore_variants=True)[0]][2:4] == ["Book", "Book‌ها"]
    assert [r["t"] for r in run("find_replace", df, find="کتاب", replace="Book")[0]][2:4] == ["كتاب", "Book‌ها"]


def test_split_with_leading_delimiter_keeps_the_empty_first_part_like_a_spreadsheet() -> None:
    rows, _ = run("split_column", pl.DataFrame({"f": ["  x  y ", "علی رضا احمدی", None]}), column="f", mode="delimiter",
                  delimiter=" ", merge_delimiters=True, max_parts=3)
    assert rows == [{"f_1": None, "f_2": "x", "f_3": "y"}, {"f_1": "علی", "f_2": "رضا", "f_3": "احمدی"}, {"f_1": None, "f_2": None, "f_3": None}]


def test_sort_puts_persian_text_in_alphabet_order_and_empty_cells_last_both_ways() -> None:
    df = pl.DataFrame({"n": ["ب", "آ", "ا", "a", "B", "1", None, "ی"], "v": range(8)})
    asc = [r["n"] for r in run("sort", df, keys=[{"column": "n"}])[0]]
    assert asc == ["1", "a", "B", "آ", "ا", "ب", "ی", None]
    desc = [r["n"] for r in run("sort", df, keys=[{"column": "n", "direction": "desc"}])[0]]
    assert desc[:-1] == list(reversed(asc[:-1])) and desc[-1] is None


def test_group_aggregate_counts_empty_groups_and_merges_letter_variants() -> None:
    df = pl.DataFrame({"city": ["كرج", "کرج", None, None, "تهران"], "amt": [1.0, 2.0, 3.0, None, None]})
    rows, _ = run("group_aggregate", df, by=["city"], ignore_variants=True,
                  aggregations=[{"fn": "sum", "column": "amt"}, {"fn": "count", "column": "amt"}, {"fn": "count"}])
    assert rows == [{"city": "كرج", "sum_amt": 3.0, "count_amt": 2, "count": 2}, {"city": None, "sum_amt": 3.0, "count_amt": 1, "count": 2},
                    {"city": "تهران", "sum_amt": 0.0, "count_amt": 0, "count": 1}]


# ------------------------------------------------------------------------------------------------ dedupe with a rule
CUSTOMERS = pl.DataFrame({
    "code": ["a", "A", "b", "b", "b", "c", None, None],
    "city": ["تهران", None, "کرج", "کرج", None, "قم", "x", "y"],
    "updated": [dt.date(2024, 1, 5), dt.date(2024, 3, 1), None, dt.date(2024, 2, 1), dt.date(2023, 12, 31), dt.date(2024, 1, 1),
                dt.date(2024, 1, 1), dt.date(2024, 5, 5)],
    "phone": ["۰۹۱", None, "", "0912", "  ", "0935", None, "0900"],
})


def test_keep_the_newest_or_the_oldest_row_of_each_group_in_the_original_order() -> None:
    newest, _ = run("remove_duplicates", CUSTOMERS, columns=["code"], keep="max", by_column="updated")
    # "a"/"A" are one customer (case-insensitive default); the empty date loses; the empty codes form one group
    assert [(r["code"], r["updated"]) for r in newest] == [("A", dt.date(2024, 3, 1)), ("b", dt.date(2024, 2, 1)),
                                                           ("c", dt.date(2024, 1, 1)), (None, dt.date(2024, 5, 5))]
    oldest, _ = run("remove_duplicates", CUSTOMERS, columns=["code"], keep="min", by_column="updated")
    assert [(r["code"], r["updated"]) for r in oldest] == [("a", dt.date(2024, 1, 5)), ("b", dt.date(2023, 12, 31)),
                                                           ("c", dt.date(2024, 1, 1)), (None, dt.date(2024, 1, 1))]


def test_keep_the_most_complete_row_counting_blank_text_as_empty_and_ties_to_the_first() -> None:
    rows, _ = run("remove_duplicates", CUSTOMERS, columns=["code"], keep="most_filled")
    assert [(r["code"], r["city"], r["phone"]) for r in rows] == [
        ("a", "تهران", "۰۹۱"), ("b", "کرج", "0912"), ("c", "قم", "0935"), (None, "y", "0900")]
    tie, _ = run("remove_duplicates", pl.DataFrame({"k": [1, 1], "v": ["x", "y"]}), columns=["k"], keep="most_filled")
    assert tie == [{"k": 1, "v": "x"}]


def test_a_rule_needs_its_column_and_a_column_needs_a_rule() -> None:
    spec = REG.get("remove_duplicates")
    assert spec is not None
    errs = spec.validate_static(spec.Params.model_validate({"keep": "max"}))
    assert [(e.code, e.path) for e in errs] == [("invalid_param", "/params/by_column")]
    assert spec.validate_static(spec.Params.model_validate({"keep": "last", "by_column": "x"}))[0].path == "/params/by_column"
    assert spec.validate_static(spec.Params.model_validate({"keep": "min", "by_column": "x"})) == []


def test_the_first_and_last_rules_are_unchanged() -> None:
    df = pl.DataFrame({"k": [1, 2, 1, 2], "v": list("abcd")})
    assert [r["v"] for r in run("remove_duplicates", df, columns=["k"])[0]] == ["a", "b"]
    assert [r["v"] for r in run("remove_duplicates", df, columns=["k"], keep="last")[0]] == ["c", "d"]


# ------------------------------------------------------------------------------------------------ map_values
CODES = pl.DataFrame({"code": ["THR", "krj", " THR", None, "XXX", "QOM", "۳"], "n": [1, 2, 3, 4, 5, 6, 7]})
CITY_TABLE = pl.DataFrame({"k": ["THR", "KRJ", "QOM", None], "v": ["تهران", "کرج", "قم", "؟"]})
MAP = {"column": "code", "lookup_key": "k", "lookup_value": "v"}


def test_map_values_adds_the_translation_and_keeps_every_row_in_order() -> None:
    rows, warns = run("map_values", CODES, CITY_TABLE, **MAP)
    assert [r["mapped"] for r in rows] == ["تهران", "krj", " THR", None, "XXX", "قم", "۳"]  # unmatched keep the original
    assert [r["n"] for r in rows] == [1, 2, 3, 4, 5, 6, 7] and warns == ["values_unmatched"]  # 'krj', ' THR', 'XXX', '۳'
    assert len(rows) == CODES.height  # a join would have multiplied or dropped rows


def test_map_values_can_ignore_spaces_and_case_and_replace_the_column_in_place() -> None:
    rows, warns = run("map_values", CODES, CITY_TABLE, **MAP, trim=True, case_sensitive=False, output="replace")
    assert list(rows[0]) == ["code", "n"]
    assert [r["code"] for r in rows] == ["تهران", "کرج", "تهران", None, "XXX", "قم", "۳"]
    assert warns == ["values_unmatched"]  # XXX and ۳; the empty code is not an unmatched value


def test_map_values_unmatched_can_become_empty_or_a_constant() -> None:
    empty, _ = run("map_values", CODES, CITY_TABLE, **MAP, trim=True, case_sensitive=False, unmatched="empty", output_name="city")
    assert [r["city"] for r in empty] == ["تهران", "کرج", "تهران", None, None, "قم", None]
    const, _ = run("map_values", CODES, CITY_TABLE, **MAP, trim=True, case_sensitive=False, unmatched="constant", unmatched_value="نامشخص")
    assert [r["mapped"] for r in const] == ["تهران", "کرج", "تهران", None, "نامشخص", "قم", "نامشخص"]  # an empty code stays empty


def test_map_values_a_mapping_key_that_repeats_is_an_error_unless_you_choose() -> None:
    table = pl.DataFrame({"k": ["THR", "THR", "KRJ"], "v": ["old", "new", "کرج"]})
    e = fails("map_values", CODES, table, **MAP)
    assert (e.code, e.errors[0].path) == ("invalid_param", "/params/lookup_key") and "1 key(s)" in e.message
    first, warns = run("map_values", CODES, table, **MAP, duplicates="first")
    last, _ = run("map_values", CODES, table, **MAP, duplicates="last")
    assert (first[0]["mapped"], last[0]["mapped"]) == ("old", "new") and warns[0] == "mapping_duplicate_keys"


def test_map_values_numbers_map_to_numbers_and_to_text_without_float_noise() -> None:
    nums = pl.DataFrame({"id": [1, 2, 3, None], "x": list("abcd")})
    prices = pl.DataFrame({"id": [1.0, 2.0], "price": [0.5, 1234.0]})
    rows, _ = run("map_values", nums, prices, column="id", lookup_key="id", lookup_value="price", unmatched="empty")
    assert [r["mapped"] for r in rows] == [0.5, 1234.0, None, None]
    text, _ = run("map_values", pl.DataFrame({"s": ["a", "b", "c"]}), pl.DataFrame({"k": ["a", "b"], "v": [1.0, 2.5]}),
                  column="s", lookup_key="k", lookup_value="v", output="replace")
    assert [r["s"] for r in text] == ["1", "2.5", "c"]  # a text column stays text; the number is written the way people read it


def test_map_values_refuses_what_it_cannot_do_instead_of_guessing() -> None:
    e = fails("map_values", pl.DataFrame({"n": [1, 2]}), pl.DataFrame({"k": ["1", "2"], "v": ["a", "b"]}), column="n", lookup_key="k", lookup_value="v")
    assert (e.code, e.errors[0].path) == ("type_mismatch", "/params/lookup_key")  # a number against text keys
    e = fails("map_values", CODES, CITY_TABLE, **{**MAP, "lookup_value": "zzz"})
    assert (e.code, e.errors[0].path) == ("unknown_column", "/params/lookup_value")
    e = fails("map_values", pl.DataFrame({"s": ["a"]}), pl.DataFrame({"k": ["a"], "v": [1]}), column="s", lookup_key="k", lookup_value="v",
              output="new_column", unmatched="constant", unmatched_value="x")
    assert e.code == "type_mismatch"  # the constant "x" does not fit the numeric mapped column
    spec = REG.get("map_values")
    assert spec is not None
    assert spec.validate_static(spec.Params.model_validate({**MAP, "unmatched": "constant"}))[0].path == "/params/unmatched_value"
    assert spec.validate_static(spec.Params.model_validate({**MAP, "unmatched_value": 1}))[0].path == "/params/unmatched_value"


# ------------------------------------------------------------------------------------------------ compare_tables
OLD = pl.DataFrame({"id": [1, 2, 3, 4, None, 5], "name": ["علی", "سارا ", "Reza", "نیما", "x", "ب"],
                    "city": ["تهران", "کرج", "قم", None, "a", "ری"], "amt": [10.0, 0.1 + 0.2, 5.0, 7.0, 1.0, 2.0]})
NEW = pl.DataFrame({"id": [1, 2, 3, 6, None, 5], "name": ["علی", "سارا", "reza", "پ", "y", "ب"],
                    "city": ["تهران", "کرج", "قم", "tab", "b", "ری"], "amt": [10.0, 0.3, 6.0, 9.0, 2.0, 2.0], "extra": [1] * 6})
CMP = {"keys": ["id"], "other_keys": ["id"]}


def test_compare_tables_reports_added_removed_and_changed_rows_with_the_changed_columns() -> None:
    rows, warns = run("compare_tables", OLD, NEW, **CMP)
    got = [(r["id"], r["status"], r["changed_columns"]) for r in rows]
    assert got == [(2, "changed", "name"), (3, "changed", "name، amt"), (4, "removed", ""), (None, "removed", ""),
                   (6, "added", ""), (None, "added", "")]  # same rows (1, 5) are left out; 0.1+0.2 equals 0.3
    assert list(rows[0]) == ["id", "status", "changed_columns", "name", "name_other", "city", "city_other", "amt", "amt_other"]
    assert (rows[1]["name"], rows[1]["name_other"], rows[1]["amt"], rows[1]["amt_other"]) == ("Reza", "reza", 5.0, 6.0)
    assert (rows[4]["name"], rows[4]["name_other"], rows[4]["amt_other"]) == (None, "پ", 9.0)  # an added row has no first values
    assert warns == ["columns_only_in_second", "comparison_summary"]


def test_compare_tables_options_decide_what_counts_as_a_difference() -> None:
    loose, warns = run("compare_tables", OLD, NEW, **CMP, trim=True, case_sensitive=False, include_unchanged=True)
    assert [(r["id"], r["status"], r["changed_columns"]) for r in loose][:5] == [
        (1, "same", ""), (2, "same", ""), (3, "changed", "amt"), (4, "removed", ""), (None, "removed", "")]
    assert next(w for w in warns if w == "comparison_summary") == "comparison_summary"
    only_amt, _ = run("compare_tables", OLD, NEW, **CMP, compare=["amt"])
    assert [(r["id"], r["status"]) for r in only_amt] == [(3, "changed"), (4, "removed"), (None, "removed"), (6, "added"), (None, "added")]


def test_compare_tables_keys_can_have_different_names_and_several_columns() -> None:
    a = pl.DataFrame({"first": ["علی", "علی", "سارا"], "year": [1400, 1401, 1400], "v": [1, 2, 3]})
    b = pl.DataFrame({"name": ["علی", "علی", "سارا"], "yr": [1400, 1401, 1401], "v": [1, 9, 3]})
    rows, _ = run("compare_tables", a, b, keys=["first", "year"], other_keys=["name", "yr"])
    assert [(r["first"], r["year"], r["status"]) for r in rows] == [("علی", 1401, "changed"), ("سارا", 1400, "removed"), ("سارا", 1401, "added")]


def test_compare_tables_needs_one_row_per_key_and_tells_which_dataset_repeats() -> None:
    dup = pl.DataFrame({"id": [1, 1, 2], "v": [1, 2, 3]})
    e = fails("compare_tables", dup, NEW, **CMP)
    assert (e.code, e.errors[0].path) == ("invalid_param", "/params/keys") and "first dataset" in e.message
    e = fails("compare_tables", OLD, dup, **CMP)
    assert e.errors[0].path == "/params/other_keys" and "second dataset" in e.message


def test_compare_tables_refuses_incompatible_columns_and_checks_its_params() -> None:
    e = fails("compare_tables", OLD, NEW.with_columns(pl.col("id").cast(pl.String)), **CMP)
    assert (e.code, e.errors[0].path) == ("type_mismatch", "/params/other_keys/0")
    e = fails("compare_tables", OLD, NEW.with_columns(pl.col("amt").cast(pl.String)), **CMP)
    assert e.code == "type_mismatch" and "'amt'" in e.message
    spec = REG.get("compare_tables")
    assert spec is not None
    for bad, path in (({"keys": ["a", "b"], "other_keys": ["a"]}, "/params/other_keys"),
                      ({**CMP, "compare": ["x", "x"]}, "/params/compare"), ({**CMP, "compare": ["id"]}, "/params/compare")):
        assert spec.validate_static(spec.Params.model_validate(bad))[0].path == path
    assert fails("compare_tables", OLD, NEW, **CMP, compare=["nope"]).code == "unknown_column"


def test_compare_tables_identical_datasets_give_an_empty_report_and_a_summary() -> None:
    rows, warns = run("compare_tables", OLD.filter(pl.col("id").is_not_null()), OLD.filter(pl.col("id").is_not_null()), **CMP)
    assert rows == [] and warns == ["comparison_summary"]


# ------------------------------------------------------------------------------------------------ resource limits
def test_unpivot_refuses_a_result_that_would_exhaust_memory_before_computing_anything(monkeypatch: pytest.MonkeyPatch) -> None:
    from gridora_dataops.ops import unpivot

    monkeypatch.setattr(unpivot, "MAX_UNPIVOT_ROWS", 5)
    df = pl.DataFrame({"id": [1, 2, 3], "a": [1, 2, 3], "b": [4, 5, 6]})
    e = fails("unpivot", df, id_columns=["id"], value_columns=["a", "b"])  # 3 rows x 2 columns = 6 > 5
    assert (e.code, e.errors[0].path) == ("result_too_large", "/params/value_columns") and "6 rows" in e.message
    assert len(run("unpivot", df, id_columns=["id"], value_columns=["a"])[0]) == 3  # 3 <= 5 still works


def test_join_and_pivot_refuse_explosions_with_a_typed_error(monkeypatch: pytest.MonkeyPatch) -> None:
    from gridora_dataops.ops import join, pivot

    monkeypatch.setattr(join, "MAX_MATCHED_ROWS", 1_000)
    many = pl.DataFrame({"k": [i % 10 for i in range(200)], "x": range(200)})
    e = fails("join", many, many.rename({"x": "y"}), how="inner", left_on=["k"], right_on=["k"])  # 10 keys x 20 x 20 = 4,000
    assert (e.code, e.errors[0].path) == ("result_too_large", "/params/left_on")
    monkeypatch.setattr(pivot, "MAX_PIVOT_COLUMNS", 3)
    wide = pl.DataFrame({"r": [1, 1, 1, 1], "c": ["a", "b", "c", "d"], "v": [1, 2, 3, 4]})
    e = fails("pivot", wide, index=["r"], columns="c", values="v", fn="sum")
    assert (e.code, e.errors[0].path) == ("result_too_large", "/params/columns")
