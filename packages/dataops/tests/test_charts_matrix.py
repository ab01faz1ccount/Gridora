"""Heatmap and treemap: how rows are combined, missing combinations, big category counts, and what they refuse."""
from __future__ import annotations

import datetime as dt
import random

import polars as pl
import pytest
from gridora_contracts.models import (
    ChartFilter,
    ChartLimit,
    ChartSeries,
    ChartSort,
    ChartSpec,
    ChartTime,
    DataTableTarget,
)

from gridora_dataops.analytics import NULL_CATEGORY
from gridora_dataops.charts import build_chart_data
from gridora_dataops.charts.common import OTHER_CATEGORY
from gridora_dataops.errors import DataOpsError


def spec(kind: str, agg: str | None = None, by: str | None = "c", **kw) -> ChartSpec:  # type: ignore[no-untyped-def]
    return ChartSpec(document_id="d", type=kind, source=DataTableTarget(table_id="t"),  # type: ignore[arg-type]
                     series=[ChartSeries(value_col="v", category_col="r", aggregate=agg)], series_by=by, **kw)  # type: ignore[arg-type]


FRAME = pl.DataFrame({"r": ["a", "a", "b", "b", "c"], "c": ["x", "y", "x", "x", "y"], "v": [1.0, 2.0, 3.0, 4.0, 5.0]})


def notes(d) -> dict:  # type: ignore[no-untyped-def]
    return {n.code: n.params for n in d.notes}


# --------------------------------------------------------------------------------- heatmap
def test_intersections_are_added_by_default_and_missing_combinations_stay_empty() -> None:
    d = build_chart_data(spec("heatmap"), FRAME)
    m = d.meta
    assert (m["rows"], m["columns"]) == (["a", "b", "c"], ["x", "y"])
    assert m["cells"] == [[1.0, 2.0], [7.0, None], [None, 5.0]]  # b/x = 3 + 4; b/y and c/x have no rows
    assert (m["min"], m["max"], m["empty_cells"], m["aggregate"]) == (1.0, 7.0, 2, "sum")
    assert "empty_values" not in notes(d)  # a sparse matrix is normal, not something to warn about


@pytest.mark.parametrize("fn,want", [("avg", 3.5), ("min", 3.0), ("max", 4.0), ("count", 2.0), ("median", 3.5), ("count_distinct", 2.0)])
def test_other_ways_of_combining(fn: str, want: float) -> None:
    assert build_chart_data(spec("heatmap", fn), FRAME).meta["cells"][1][0] == want


def test_zero_is_a_value_and_all_empty_is_not() -> None:
    f = pl.DataFrame({"r": ["a", "a"], "c": ["x", "y"], "v": [0.0, None]}, schema={"r": pl.String, "c": pl.String, "v": pl.Float64})
    assert build_chart_data(spec("heatmap"), f).meta["cells"] == [[0.0, None]]


def test_negative_values_are_fine_and_the_range_covers_them() -> None:
    f = pl.DataFrame({"r": ["a", "b"], "c": ["x", "x"], "v": [-3.0, 5.0]})
    m = build_chart_data(spec("heatmap"), f).meta
    assert (m["min"], m["max"]) == (-3.0, 5.0)


def test_empty_categories_get_their_own_row_and_column() -> None:
    f = pl.DataFrame({"r": ["a", None], "c": [None, "x"], "v": [1.0, 2.0]}, schema={"r": pl.String, "c": pl.String, "v": pl.Float64})
    m = build_chart_data(spec("heatmap"), f).meta
    assert m["rows"] == ["a", NULL_CATEGORY] and m["columns"] == [NULL_CATEGORY, "x"]


def test_both_categories_are_required_and_the_value_must_be_numeric() -> None:
    with pytest.raises(DataOpsError) as e:
        build_chart_data(spec("heatmap", by=None), FRAME)
    assert e.value.errors[0].path == "/series_by" and e.value.errors[0].hint
    no_rows = ChartSpec(document_id="d", type="heatmap", source=DataTableTarget(table_id="t"), series=[ChartSeries(value_col="v")], series_by="c")
    with pytest.raises(DataOpsError) as e2:
        build_chart_data(no_rows, FRAME)
    assert e2.value.errors[0].path == "/series/0/category_col"
    with pytest.raises(DataOpsError) as e3:
        build_chart_data(spec("heatmap"), FRAME.with_columns(pl.col("v").cast(pl.String)))
    assert e3.value.code == "type_mismatch"


def test_rows_and_columns_can_be_ordered_by_name_value_or_by_hand() -> None:
    f = pl.DataFrame({"r": ["b", "a", "c", "a"], "c": ["y", "x", "x", "y"], "v": [1.0, 5.0, 9.0, 2.0]})
    d = build_chart_data(spec("heatmap", sort=ChartSort(by="value", direction="desc"), series_sort=ChartSort(by="category", direction="desc")), f)
    assert d.meta["rows"] == ["c", "a", "b"] and d.meta["columns"] == ["y", "x"]
    assert d.meta["cells"] == [[None, 9.0], [2.0, 5.0], [1.0, None]]  # the cells moved with their labels
    manual = build_chart_data(spec("heatmap", series_sort=ChartSort(order=["y", "x"])), f)
    assert manual.meta["columns"] == ["y", "x"]


def test_top_n_on_rows_and_on_columns_with_other_keeping_the_totals() -> None:
    f = pl.DataFrame({"r": ["a", "b", "c", "d"] * 3, "c": ["x"] * 4 + ["y"] * 4 + ["z"] * 4, "v": [float(i + 1) for i in range(12)]})
    d = build_chart_data(spec("heatmap", limit=ChartLimit(top_n=2, other=True), series_limit=ChartLimit(top_n=1, other=True)), f)
    assert d.meta["rows"] == ["d", "c", OTHER_CATEGORY] and d.meta["columns"] == ["z", OTHER_CATEGORY]
    total = sum(v for row in d.meta["cells"] for v in row if v is not None)
    assert total == sum(range(1, 13))  # nothing lost by merging
    limited = [x.params for x in d.notes if x.code == "categories_limited"]
    assert {"shown": 2, "total": 4} in limited and {"shown": 1, "total": 3, "axis": "columns"} in limited  # rows, then columns
    assert any(x.code == "other_merged" and x.params.get("axis") == "columns" for x in d.notes)


def test_other_is_refused_for_averages_where_the_problem_is() -> None:
    with pytest.raises(DataOpsError) as e:
        build_chart_data(spec("heatmap", "avg", series_limit=ChartLimit(top_n=1, other=True)), FRAME)
    assert e.value.errors[0].path == "/series_limit/other"


def test_too_many_rows_or_columns_come_with_a_way_out() -> None:
    many_rows = pl.DataFrame({"r": [f"r{i}" for i in range(201)], "c": ["x"] * 201, "v": [1.0] * 201})
    with pytest.raises(DataOpsError) as e:
        build_chart_data(spec("heatmap"), many_rows)
    assert e.value.code == "chart_too_many_categories" and e.value.errors[0].hint
    assert len(build_chart_data(spec("heatmap", limit=ChartLimit(top_n=10)), many_rows).meta["rows"]) == 10
    many_cols = pl.DataFrame({"r": ["a"] * 31, "c": [f"c{i}" for i in range(31)], "v": [1.0] * 31})
    with pytest.raises(DataOpsError) as e2:
        build_chart_data(spec("heatmap"), many_cols)
    assert e2.value.code == "chart_too_many_series"
    assert len(build_chart_data(spec("heatmap", series_limit=ChartLimit(top_n=5)), many_cols).meta["columns"]) == 5


def test_rows_can_be_dates_in_either_calendar() -> None:
    f = pl.DataFrame({"r": [dt.date(2025, 3, 21), dt.date(2025, 4, 25), dt.date(2025, 3, 25)], "c": ["x", "x", "y"], "v": [1.0, 2.0, 4.0]})
    m = build_chart_data(spec("heatmap", time=ChartTime(granularity="month", calendar="jalali")), f).meta
    assert m["rows"] == ["1404/01", "1404/02"] and m["cells"] == [[1.0, 4.0], [2.0, None]]


def test_chart_conditions_apply_and_extra_series_are_reported() -> None:
    d = build_chart_data(spec("heatmap", filters=[ChartFilter(column="r", op="eq", value="a")]), FRAME)
    assert d.meta["rows"] == ["a"]
    two = spec("heatmap").model_copy(update={"series": [ChartSeries(value_col="v", category_col="r"), ChartSeries(value_col="v", category_col="r")]})
    assert notes(build_chart_data(two, FRAME))["extra_series_ignored"] == {"count": 1}


def test_no_rows_is_an_empty_matrix() -> None:
    m = build_chart_data(spec("heatmap"), FRAME.head(0)).meta
    assert m["rows"] == [] and m["cells"] == [] and m["min"] is None


def test_a_hundred_thousand_rows_are_combined_quickly_and_the_same_way_every_time() -> None:
    rnd = random.Random(3)
    f = pl.DataFrame({"r": [f"r{rnd.randrange(150)}" for _ in range(100_000)], "c": [f"c{rnd.randrange(20)}" for _ in range(100_000)],
                      "v": [rnd.random() for _ in range(100_000)]})
    a, b = build_chart_data(spec("heatmap"), f), build_chart_data(spec("heatmap"), f)
    assert a.meta == b.meta and len(a.meta["rows"]) == 150 and len(a.meta["columns"]) == 20


# --------------------------------------------------------------------------------- treemap
def tree(frame: pl.DataFrame = FRAME, **kw):  # type: ignore[no-untyped-def]
    return build_chart_data(spec("treemap", **kw), frame)


def test_one_level_areas_are_the_added_values_biggest_first() -> None:
    d = tree(by=None)
    assert [(n["name"], n["value"]) for n in d.meta["nodes"]] == [("b", 7.0), ("c", 5.0), ("a", 3.0)]
    assert d.meta["total"] == 15.0 and d.meta["levels"] == 1 and all(n["children"] == [] for n in d.meta["nodes"])
    assert d.categories == ["b", "c", "a"] and d.series[0]["values"] == [7.0, 5.0, 3.0]


def test_two_levels_parents_add_up_their_children_and_the_leaves_add_up_to_the_total() -> None:
    d = tree()
    nodes = d.meta["nodes"]
    for n in nodes:
        assert n["value"] == sum(c["value"] for c in n["children"])
    assert sum(c["value"] for n in nodes for c in n["children"]) == d.meta["total"] == 15.0
    a = next(n for n in nodes if n["name"] == "a")
    assert [(c["name"], c["value"]) for c in a["children"]] == [("y", 2.0), ("x", 1.0)]


def test_non_positive_and_empty_values_cannot_have_an_area_and_are_counted() -> None:
    f = pl.DataFrame({"r": ["a", "b", "c", "d"], "c": ["x"] * 4, "v": [5.0, -2.0, 0.0, None]}, schema={"r": pl.String, "c": pl.String, "v": pl.Float64})
    d = tree(f, by=None)
    assert [n["name"] for n in d.meta["nodes"]] == ["a"]
    assert notes(d) == {"empty_values": {"count": 1}, "negative_values": {"count": 1}, "zero_values": {"count": 1}}


def test_nothing_positive_is_an_error_with_a_hint() -> None:
    with pytest.raises(DataOpsError) as e:
        tree(pl.DataFrame({"r": ["a", "b"], "c": ["x", "y"], "v": [-1.0, 0.0]}))
    assert e.value.code == "invalid_param" and e.value.errors[0].hint


def test_averages_make_sense_for_one_level_but_not_for_parts_of_a_whole() -> None:
    assert {n["name"]: n["value"] for n in tree(by=None, agg="avg").meta["nodes"]} == {"a": 1.5, "b": 3.5, "c": 5.0}
    with pytest.raises(DataOpsError) as e:
        tree(agg="avg")
    assert e.value.errors[0].path == "/series/0/aggregate"


def test_count_gives_the_number_of_rows_per_box() -> None:
    assert {n["name"]: n["value"] for n in tree(by=None, agg="count").meta["nodes"]} == {"a": 2.0, "b": 2.0, "c": 1.0}


def test_top_n_with_other_on_the_first_level_keeps_the_total_and_the_children_of_the_rest() -> None:
    d = tree(limit=ChartLimit(top_n=1, other=True))
    names = [n["name"] for n in d.meta["nodes"]]
    assert names == ["b", OTHER_CATEGORY] and d.meta["total"] == 15.0
    other = d.meta["nodes"][1]
    assert other["value"] == 8.0 and sum(c["value"] for c in other["children"]) == 8.0
    assert notes(d)["other_merged"] == {"count": 2}


def test_series_limit_keeps_the_biggest_children_of_each_parent() -> None:
    f = pl.DataFrame({"r": ["a"] * 4, "c": ["w", "x", "y", "z"], "v": [1.0, 4.0, 3.0, 2.0]})
    d = tree(f, series_limit=ChartLimit(top_n=2, other=True))
    kids = d.meta["nodes"][0]["children"]
    assert [(k["name"], k["value"]) for k in kids] == [("x", 4.0), ("y", 3.0), (OTHER_CATEGORY, 3.0)]
    assert d.meta["nodes"][0]["value"] == 10.0  # the parent keeps its full size


def test_the_order_can_be_changed_and_empty_categories_get_a_box() -> None:
    f = pl.DataFrame({"r": ["b", None, "a"], "c": ["x"] * 3, "v": [3.0, 2.0, 1.0]}, schema={"r": pl.String, "c": pl.String, "v": pl.Float64})
    assert [n["name"] for n in tree(f, by=None).meta["nodes"]] == ["b", NULL_CATEGORY, "a"]
    assert [n["name"] for n in tree(f, by=None, sort=ChartSort(by="category")).meta["nodes"]] == ["a", "b", NULL_CATEGORY]


def test_too_many_boxes_is_an_error_with_a_way_out() -> None:
    f = pl.DataFrame({"r": [f"r{i}" for i in range(501)], "c": ["x"] * 501, "v": [1.0] * 501})
    with pytest.raises(DataOpsError) as e:
        tree(f)
    assert e.value.code == "chart_too_many_categories" and e.value.errors[0].hint
    assert len(tree(f, by=None, limit=ChartLimit(top_n=20, other=True)).meta["nodes"]) == 21


def test_a_treemap_needs_a_category_and_a_numeric_value() -> None:
    bare = ChartSpec(document_id="d", type="treemap", source=DataTableTarget(table_id="t"), series=[ChartSeries(value_col="v")])
    with pytest.raises(DataOpsError) as e:
        build_chart_data(bare, FRAME)
    assert e.value.errors[0].path == "/series/0/category_col"
    with pytest.raises(DataOpsError) as e2:
        tree(FRAME.with_columns(pl.col("v").cast(pl.String)))
    assert e2.value.code == "type_mismatch"


def test_nothing_is_added_twice_when_the_same_pair_repeats() -> None:
    f = pl.DataFrame({"r": ["a", "a", "a"], "c": ["x", "x", "y"], "v": [1.0, 1.0, 1.0]})
    d = tree(f)
    assert d.meta["total"] == 3.0 and d.meta["nodes"][0]["children"][0] == {"name": "x", "value": 2.0}
