"""Why rows found no partner in a join (contract 0.12.0): counts and the setting that would have matched them."""
from __future__ import annotations

import polars as pl

from gridora_dataops.keydiag import diagnose_join

Y = "\u064a"  # Arabic yeh


def diag(left, right, how="inner", **opts):
    o = {"trim": False, "case_sensitive": True, "ignore_variants": False, **opts}
    from gridora_dataops.ops_common import text_key

    k = {n: o[n] for n in ("trim", "case_sensitive", "ignore_variants")}
    lk = [text_key(pl.col("k"), **k).alias("__jk0")]
    rk = [text_key(pl.col("k"), **k).alias("__jk0")]
    return diagnose_join(left, right, lk, rk, ["__jk0"], ["k"], ["k"], how, **o)


def by_code(ws):
    return {w.code + ":" + str(w.params.get("side", "")): w for w in ws}


def test_a_trailing_space_is_named_as_the_reason_with_the_setting_that_fixes_it() -> None:
    left = pl.DataFrame({"k": ["علی ", "سارا", "رضا"]})
    right = pl.DataFrame({"k": ["علی", "سارا", "رضا"], "v": [1, 2, 3]})
    ws = by_code(diag(left, right))
    assert ws["join_unmatched:"].params["left"] == 1 and ws["join_unmatched:"].params["right"] == 1
    cause = ws["join_cause_edge_space:left"]
    assert cause.params["rows"] == 1 and cause.params["option"] == "trim" and cause.params["value"] is True


def test_arabic_letters_and_capitals_are_told_apart() -> None:
    left = pl.DataFrame({"k": ["مر" + Y + "م", "Tehran", "Karaj"]})
    right = pl.DataFrame({"k": ["مریم", "tehran", "Karaj"]})
    ws = by_code(diag(left, right))
    assert ws["join_cause_variant:left"].params["option"] == "ignore_variants"
    assert ws["join_cause_case:left"].params["option"] == "case_sensitive" and ws["join_cause_case:left"].params["value"] is False
    assert "join_cause_edge_space:left" not in ws


def test_a_setting_that_is_already_on_is_never_blamed() -> None:
    left = pl.DataFrame({"k": ["علی "]})
    right = pl.DataFrame({"k": ["علی"]})
    assert diag(left, right, trim=True) == []  # they match: nothing to explain
    left2 = pl.DataFrame({"k": ["علی ", "x"]})
    right2 = pl.DataFrame({"k": ["علی", "y"]})
    ws = by_code(diag(left2, right2, trim=True))
    assert "join_cause_edge_space:left" not in ws and ws["join_unmatched:"].params["left"] == 1


def test_everything_matches_means_no_warning_and_a_missing_value_is_just_missing() -> None:
    assert diag(pl.DataFrame({"k": ["a", "b"]}), pl.DataFrame({"k": ["a", "b"]})) == []
    ws = by_code(diag(pl.DataFrame({"k": ["a", "zzz"]}), pl.DataFrame({"k": ["a", "b"]}), how="left"))
    assert set(ws) == {"join_unmatched:"} and ws["join_unmatched:"].severity == "warn"  # the right table's 'b' is dropped
    only_left = by_code(diag(pl.DataFrame({"k": ["a", "zzz"]}), pl.DataFrame({"k": ["a"]}), how="left"))
    assert only_left["join_unmatched:"].severity == "info"  # a left join keeps unmatched left rows


def test_numbers_have_no_text_causes_but_still_count_unmatched() -> None:
    left = pl.DataFrame({"k": [1, 2, 3]})
    right = pl.DataFrame({"k": [1, 2]})
    from gridora_dataops.keydiag import diagnose_join as dj

    ws = dj(left, right, [pl.col("k").alias("__jk0")], [pl.col("k").alias("__jk0")], ["__jk0"], ["k"], ["k"], "inner",
            trim=False, case_sensitive=True, ignore_variants=False)
    assert [w.code for w in ws] == ["join_unmatched"]


def test_the_join_operation_carries_the_diagnosis_into_its_plan() -> None:
    from gridora_dataops.ops.join import JoinOp, JoinParams
    from gridora_dataops.spec import PlanEnv

    left = pl.DataFrame({"k": ["علی ", "سارا"]})
    right = pl.DataFrame({"k": ["علی", "سارا"], "v": [1, 2]})
    out = JoinOp().plan(left, JoinParams(how="inner", left_on=["k"], right_on=["k"]), PlanEnv(extra_frames=[right]))
    assert "join_cause_edge_space" in [w.code for w in out.warnings]
    loose = JoinOp().plan(left, JoinParams(how="inner", left_on=["k"], right_on=["k"], trim=True), PlanEnv(extra_frames=[right]))
    assert [w.code for w in loose.warnings] == []
