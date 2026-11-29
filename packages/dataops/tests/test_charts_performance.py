"""Generous guards against the kind of slowdown that matters (a Python loop over every row), not benchmarks.
Bounds are several times what a normal machine needs, so they only trip on a real regression."""
from __future__ import annotations

import datetime as dt
import random
import time

import polars as pl
import pytest
from gridora_contracts.models import ChartLimit, ChartSeries, ChartSpec, ChartTime, DataTableTarget

from gridora_dataops.charts import build_chart_data
from gridora_dataops.charts.profile import profile_frame

N = 300_000
BUDGET_S = 3.0


@pytest.fixture(scope="module")
def big() -> pl.DataFrame:
    rnd = random.Random(11)
    base = dt.date(2021, 1, 1)
    return pl.DataFrame({
        "cat": [f"c{rnd.randrange(200)}" for _ in range(N)], "cat2": [f"k{rnd.randrange(12)}" for _ in range(N)],
        "num": [rnd.gauss(50, 9) for _ in range(N)], "num2": [rnd.random() for _ in range(N)],
        "day": [base + dt.timedelta(days=rnd.randrange(900)) for _ in range(N)],
    })


def spec(kind: str, series: list[ChartSeries], **kw) -> ChartSpec:  # type: ignore[no-untyped-def]
    return ChartSpec(document_id="d", type=kind, source=DataTableTarget(table_id="t"), series=series, **kw)  # type: ignore[arg-type]


CASES = {
    "bar": lambda: spec("bar", [ChartSeries(value_col="num", category_col="cat", aggregate="sum")], limit=ChartLimit(top_n=20)),
    "line over jalali months": lambda: spec("line", [ChartSeries(value_col="num", category_col="day", aggregate="avg")],
                                            time=ChartTime(granularity="month", calendar="jalali")),
    "line over hijri months": lambda: spec("line", [ChartSeries(value_col="num", category_col="day", aggregate="avg")],
                                           time=ChartTime(granularity="month", calendar="hijri")),
    "pie": lambda: spec("pie", [ChartSeries(value_col="num", category_col="cat2", aggregate="sum")]),
    "scatter": lambda: spec("scatter", [ChartSeries(value_col="num2", category_col="num")], series_by="cat2"),
    "histogram": lambda: spec("histogram", [ChartSeries(value_col="num")]),
    "boxplot": lambda: spec("boxplot", [ChartSeries(value_col="num", category_col="cat2")]),
    "heatmap": lambda: spec("heatmap", [ChartSeries(value_col="num", category_col="cat", aggregate="sum")], series_by="cat2", limit=ChartLimit(top_n=40)),
    "treemap": lambda: spec("treemap", [ChartSeries(value_col="num", category_col="cat2", aggregate="sum")]),
    "waterfall over months": lambda: spec("waterfall", [ChartSeries(value_col="num", category_col="day")], time=ChartTime(granularity="month")),
}


@pytest.mark.parametrize("name", list(CASES))
def test_a_chart_of_300k_rows_is_computed_in_seconds_not_minutes(name: str, big: pl.DataFrame) -> None:
    start = time.perf_counter()
    build_chart_data(CASES[name](), big)
    assert time.perf_counter() - start < BUDGET_S, name


def test_profiling_300k_rows_is_quick_too(big: pl.DataFrame) -> None:
    start = time.perf_counter()
    profile_frame(big)
    assert time.perf_counter() - start < BUDGET_S


def test_the_payload_stays_small_however_many_rows_there_are(big: pl.DataFrame) -> None:
    """What travels to the browser depends on the number of categories/bins/points, never on the number of rows."""
    scatter = build_chart_data(CASES["scatter"](), big)
    assert len(scatter.categories) <= 5000
    hist = build_chart_data(CASES["histogram"](), big)
    assert len(hist.meta["counts"]) <= 51
    box = build_chart_data(CASES["boxplot"](), big)
    assert sum(len(b["outliers"]) for b in box.meta["boxes"]) <= 300 * 12
