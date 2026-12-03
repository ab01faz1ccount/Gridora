"""Waterfall: running totals, order, marked totals, dates, and what it refuses."""
from __future__ import annotations

import datetime as dt
import itertools

import polars as pl
import pytest
from gridora_contracts.models import (
    ChartFilter,
    ChartLimit,
    ChartOptions,
    ChartSeries,
    ChartSort,
    ChartSpec,
    ChartTime,
    DataTableTarget,
)

from gridora_dataops.analytics import NULL_CATEGORY
from gridora_dataops.charts import build_chart_data
from gridora_dataops.errors import DataOpsError


def wf(frame: pl.DataFrame, agg: str | None = None, **kw):  # type: ignore[no-untyped-def]
    spec = ChartSpec(document_id="d", type="waterfall", source=DataTableTarget(table_id="t"),
                     series=[ChartSeries(value_col="v", category_col="s", aggregate=agg)], **kw)  # type: ignore[arg-type]
    return build_chart_data(spec, frame)


def frame(steps: list[str], vals: list) -> pl.DataFrame:
    return pl.DataFrame({"s": steps, "v": vals}, schema={"s": pl.String, "v": pl.Float64})


def notes(d) -> dict:  # type: ignore[no-untyped-def]
    return {n.code: n.params for n in d.notes}


BASE = frame(["Start", "Sales", "Costs", "Tax"], [100.0, 50.0, -30.0, -12.5])


def test_every_step_starts_where_the_last_one_ended_and_the_total_is_their_sum() -> None:
    d = wf(BASE)
    s = d.meta["steps"]
    assert [(x["start"], x["end"], x["type"]) for x in s] == [(0.0, 100.0, "increase"), (100.0, 150.0, "increase"), (150.0, 120.0, "decrease"), (120.0, 107.5, "decrease")]
    assert d.meta["total"] == 107.5 == sum(x["delta"] for x in s)
    assert d.categories == ["Start", "Sales", "Costs", "Tax"] and d.series[0]["values"] == [100.0, 50.0, -30.0, -12.5]
    for a, b in itertools.pairwise(s):
        assert b["start"] == a["end"]


def test_the_order_of_the_rows_is_the_order_of_the_steps_and_repeats_stay_separate_steps() -> None:
    d = wf(frame(["b", "a", "b"], [1.0, 2.0, 3.0]))
    assert d.categories == ["b", "a", "b"] and [x["end"] for x in d.meta["steps"]] == [1.0, 3.0, 6.0]


def test_a_final_total_bar_can_be_added() -> None:
    d = wf(BASE, options=ChartOptions(show_total=True))
    last = d.meta["steps"][-1]
    assert (last["type"], last["start"], last["end"], last["delta"]) == ("final", 0.0, 107.5, 107.5) and d.meta["final"] is True
    assert wf(BASE).meta["final"] is False


def test_the_running_total_may_go_below_zero_and_cross_it() -> None:
    d = wf(frame(["a", "b", "c"], [-5.0, -3.0, 10.0]))
    assert [(x["start"], x["end"]) for x in d.meta["steps"]] == [(0.0, -5.0), (-5.0, -8.0), (-8.0, 2.0)]


def test_a_zero_change_is_its_own_kind_not_an_increase() -> None:
    assert wf(frame(["a"], [0.0])).meta["steps"][0]["type"] == "zero"


def test_rows_marked_as_totals_show_the_running_sum_and_ignore_their_own_value() -> None:
    f = frame(["Q1 a", "Q1 b", "Q1 total", "Q2 a", "Q2 total"], [10.0, 5.0, 999.0, 7.0, 0.0])
    d = wf(f, options=ChartOptions(totals=["Q1 total", "Q2 total"]))
    s = d.meta["steps"]
    assert [(x["name"], x["type"], x["end"]) for x in s] == [("Q1 a", "increase", 10.0), ("Q1 b", "increase", 15.0), ("Q1 total", "total", 15.0), ("Q2 a", "increase", 22.0), ("Q2 total", "total", 22.0)]
    assert s[2]["start"] == 0.0 and d.meta["total"] == 22.0  # a total bar stands on the axis; the sum goes on from the same value


def test_a_total_name_that_is_not_in_the_data_is_reported_not_fatal() -> None:
    d = wf(BASE, options=ChartOptions(totals=["Gone"]))
    assert notes(d)["totals_unmatched"] == {"count": 1} and d.meta["total"] == 107.5


def test_empty_values_are_left_out_and_counted_not_treated_as_zero() -> None:
    d = wf(frame(["a", "b", "c"], [1.0, None, 3.0]))
    assert d.categories == ["a", "c"] and d.meta["total"] == 4.0 and notes(d)["rows_excluded"] == {"count": 1, "reason": "empty_value"}


def test_empty_and_unnamed_steps() -> None:
    d = wf(pl.DataFrame({"s": [None, "x"], "v": [1.0, 2.0]}, schema={"s": pl.String, "v": pl.Float64}))
    assert d.categories == [NULL_CATEGORY, "x"]
    e = wf(frame([], []))
    assert e.categories == [] and e.meta["steps"] == [] and e.meta["total"] == 0.0


def test_floating_point_noise_does_not_reach_the_numbers() -> None:
    d = wf(frame(["a", "b", "c"], [0.1, 0.2, -0.3]))
    assert [x["end"] for x in d.meta["steps"]] == [0.1, 0.3, 0.0] and d.meta["total"] == 0.0


def test_duplicate_steps_can_be_added_up_in_order_of_first_appearance() -> None:
    d = wf(frame(["b", "a", "b"], [1.0, 2.0, 3.0]), agg="sum")
    assert d.categories == ["b", "a"] and d.series[0]["values"] == [4.0, 2.0]


def test_dates_become_ordered_periods_added_per_period_in_either_calendar() -> None:
    f = pl.DataFrame({"s": [dt.date(2025, 4, 25), dt.date(2025, 3, 21), dt.date(2025, 3, 25)], "v": [5.0, 10.0, -2.0]})
    spec = ChartSpec(document_id="d", type="waterfall", source=DataTableTarget(table_id="t"),
                     series=[ChartSeries(value_col="v", category_col="s")], time=ChartTime(granularity="month", calendar="jalali"))
    d = build_chart_data(spec, f)
    assert d.categories_kind == "time" and d.categories == ["1404/01", "1404/02"]  # 03-21 and 03-25 are in Farvardin
    assert [x["delta"] for x in d.meta["steps"]] == [8.0, 5.0] and d.meta["total"] == 13.0


def test_sorting_by_change_is_available_without_totals() -> None:
    d = wf(BASE, sort=ChartSort(by="value", direction="desc"))
    assert d.categories == ["Start", "Sales", "Tax", "Costs"] and [x["end"] for x in d.meta["steps"]] == [100.0, 150.0, 137.5, 107.5]
    with pytest.raises(DataOpsError) as e:
        wf(BASE, sort=ChartSort(by="value"), options=ChartOptions(totals=["Sales"]))
    assert e.value.errors[0].path == "/sort" and e.value.errors[0].hint


def test_things_that_would_break_the_order_or_the_sum_are_refused_where_they_are_set() -> None:
    cases = [({"limit": ChartLimit(top_n=3)}, None, "/limit"), ({"series_by": "s"}, None, "/series_by"), ({}, "avg", "/series/0/aggregate")]
    for kw, agg, path in cases:
        with pytest.raises(DataOpsError) as e:
            wf(BASE, agg=agg, **kw)
        assert e.value.errors[0].path == path
    bare = ChartSpec(document_id="d", type="waterfall", source=DataTableTarget(table_id="t"), series=[ChartSeries(value_col="v")])
    with pytest.raises(DataOpsError) as e2:
        build_chart_data(bare, BASE)
    assert e2.value.errors[0].path == "/series/0/category_col"
    with pytest.raises(DataOpsError) as e3:
        wf(BASE.with_columns(pl.col("v").cast(pl.String)))
    assert e3.value.code == "type_mismatch"


def test_too_many_steps_is_an_error_with_a_way_out() -> None:
    with pytest.raises(DataOpsError) as e:
        wf(frame([f"s{i}" for i in range(101)], [1.0] * 101))
    assert e.value.code == "chart_too_many_categories" and e.value.errors[0].hint
    assert len(wf(frame([f"s{i}" for i in range(100)], [1.0] * 100)).categories) == 100
    with pytest.raises(DataOpsError):  # the final bar counts too
        wf(frame([f"s{i}" for i in range(100)], [1.0] * 100), options=ChartOptions(show_total=True))


def test_chart_conditions_apply_first_and_extra_series_are_reported() -> None:
    d = wf(BASE, filters=[ChartFilter(column="v", op="gt", value=0)])
    assert d.categories == ["Start", "Sales"] and d.meta["total"] == 150.0
    two = ChartSpec(document_id="d", type="waterfall", source=DataTableTarget(table_id="t"),
                    series=[ChartSeries(value_col="v", category_col="s"), ChartSeries(value_col="v", category_col="s")])
    assert notes(build_chart_data(two, BASE))["extra_series_ignored"] == {"count": 1}
