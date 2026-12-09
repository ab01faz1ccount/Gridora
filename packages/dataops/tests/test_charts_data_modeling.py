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
