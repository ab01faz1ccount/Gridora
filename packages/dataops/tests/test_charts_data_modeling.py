"""Names as the axis: every row keeps its own bar, and combining rows is always said out loud."""
import polars as pl
from gridora_contracts.models import ChartSeries, ChartSpec, DataTableTarget

from gridora_dataops.charts.adapters import build_cartesian
from gridora_dataops.charts.profile import _column, _suggestions


def _frame(names: list[str]) -> pl.DataFrame:
    return pl.DataFrame({"name": names, "age": [20 + i % 40 for i in range(len(names))]})


def _spec(agg):
    return ChartSpec(document_id="d", source=DataTableTarget(table_id="t"), type="bar",
                     series=[ChartSeries(name="age", value_col=1, category_col=0, aggregate=agg)])


def test_unique_names_are_a_category_axis_even_past_200_rows():
    f = _frame([f"n{i}" for i in range(1000)])
    cols = [_column(i, c, f[c]) for i, c in enumerate(f.columns)]
    assert cols[0].looks_like == "identifier"
    bar = next(s for s in _suggestions(cols, f.height) if s.type == "bar")
    assert bar.series[0].category_col == 0 and bar.series[0].aggregate is None
    assert len(build_cartesian(_spec(None), f).categories) == 1000


def test_repeated_names_combine_but_say_so():
    f = _frame([f"n{i % 11}" for i in range(200)])
    d = build_cartesian(_spec("avg"), f)
    assert len(d.categories) == 11
    note = next(n for n in d.notes if n.code == "rows_grouped")
    assert (note.params["rows"], note.params["groups"]) == (200, 11)
    assert not [n for n in build_cartesian(_spec(None), f).notes if n.code == "rows_grouped"]


def _stat(name, values):
    s = pl.Series(name, values)
    return _column(0, name, s).stat_type


def test_statistical_types():
    n = 1000
    assert _stat("grade", ["low", "medium", "high"] * 50) == "ordinal"
    assert _stat("level", ["کم", "متوسط", "زیاد"] * 50) == "ordinal"
    assert _stat("city", ["Tehran", "Shiraz", "Yazd"] * 50) == "nominal"
    assert _stat("flag", [True, False] * 50) == "boolean"
    assert _stat("kids", [i % 5 for i in range(n)]) == "discrete"
    assert _stat("height", [150 + i * 0.1 for i in range(n)]) == "continuous"
    assert _stat("price", [1000 + i * 7 for i in range(n)]) == "continuous"  # whole but with a huge range of values
    assert _stat("user_id", list(range(n))) == "identifier"
    assert _stat("name", [f"n{i}" for i in range(n)]) == "identifier"
    assert _stat("empty", [None] * 5) is None


import time

import pytest

from gridora_dataops.charts.adapters import build_cartesian as _bc  # noqa: F401


@pytest.mark.parametrize("n", [200, 1_000, 10_000, 100_000])
def test_every_record_counts_at_every_size(n):
    """Rows are never dropped or merged behind the person's back. Up to the category limit every row is a bar; past it
    the chart refuses out loud (with a hint) instead of quietly showing a part, and Top N / grouping always work."""
    from gridora_contracts.models import ChartLimit

    from gridora_dataops.errors import DataOpsError
    f = pl.DataFrame({"name": [f"p{i}" for i in range(n)], "age": [18 + i % 60 for i in range(n)]})
    t0 = time.perf_counter()
    if n <= 5000:
        d = build_cartesian(_spec(None), f)
        assert len(d.categories) == n and len(d.series[0]["values"]) == n and not d.notes
    else:
        with pytest.raises(DataOpsError) as e:
            build_cartesian(_spec(None), f)
        assert e.value.code == "chart_too_many_categories" and e.value.errors[0].hint
        top = _spec(None).model_copy(update={"limit": ChartLimit(top_n=20)})
        assert len(build_cartesian(top, f).categories) == 20
    grouped = build_cartesian(_spec("avg"), f.with_columns(pl.col("name").str.slice(0, 2).alias("name")))
    assert any(n_.code == "rows_grouped" for n_ in grouped.notes)
    assert time.perf_counter() - t0 < 10
