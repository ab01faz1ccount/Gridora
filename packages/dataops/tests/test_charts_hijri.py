"""Hijri (tabular Islamic civil) on chart date axes: same rule as the grid, real period buckets, readable text dates."""
from __future__ import annotations

import datetime as dt

import polars as pl
import pytest
from gridora_contracts.models import ChartSeries, ChartSpec, ChartTime, DataTableTarget

from gridora_dataops.charts import build_chart_data
from gridora_dataops.persian import hijri

# values the workbook engine gives for the same dates (the grid and the charts must agree)
GOLDEN = [(dt.date(2025, 3, 30), (1446, 9, 30)), (dt.date(2026, 11, 29), (1448, 6, 18)), (dt.date(2000, 1, 1), (1420, 9, 24)),
          (dt.date(2025, 6, 26), (1446, 12, 29))]


@pytest.mark.parametrize("d,ymd", GOLDEN)
def test_known_dates_convert_both_ways(d: dt.date, ymd: tuple[int, int, int]) -> None:
    assert hijri.from_date(d) == ymd
    assert hijri.to_date(*ymd) == d


def test_not_real_dates_and_dates_before_the_calendar_are_unconvertible_not_guessed() -> None:
    assert hijri.to_date(1446, 13, 1) is None and hijri.to_date(1446, 2, 30) is None and hijri.to_date(0, 1, 1) is None
    assert hijri.from_date(dt.date(300, 1, 1)) is None
    for y in range(1440, 1470):  # day 30 of the last month exists only in leap years (30-year cycle rule)
        assert (hijri.to_date(y, 12, 30) is not None) == ((11 * y + 14) % 30 < 11), y


def test_agrees_with_the_workbook_engine_over_five_centuries() -> None:
    cal = pytest.importorskip("gridora_engine.formula.calendars")
    d, end = dt.date(1700, 1, 1), dt.date(2200, 1, 1)
    while d < end:
        assert hijri.from_date(d) == cal.from_ordinal("hijri", d.toordinal()), d
        d += dt.timedelta(days=1)
    for y in range(1, 1700, 7):
        for m in range(1, 13):
            o = cal.to_ordinal("hijri", y, m, 1)
            assert hijri.to_date(y, m, 1) == (dt.date.fromordinal(o) if o > 0 else None), (y, m)


def line(frame: pl.DataFrame, gran: str):  # type: ignore[no-untyped-def]
    spec = ChartSpec(document_id="d", type="line", source=DataTableTarget(table_id="t"),
                     series=[ChartSeries(value_col="v", category_col="d", aggregate="sum")], time=ChartTime(granularity=gran, calendar="hijri"))  # type: ignore[arg-type]
    return build_chart_data(spec, frame)


DAYS = pl.DataFrame({"d": [dt.date(2025, 3, 30), dt.date(2025, 3, 1), dt.date(2025, 4, 2), dt.date(2025, 6, 27)], "v": [1.0, 2.0, 4.0, 8.0]})


def test_months_are_hijri_months_in_time_order_with_the_first_day_as_their_start() -> None:
    d = line(DAYS, "month")
    assert d.labels == ["1446/09", "1446/10", "1447/01"] and d.categories_kind == "time"
    assert d.series[0]["values"] == [3.0, 4.0, 8.0]  # 03-01 and 03-30 are Ramadan 1446; 04-02 is Shawwal
    for iso, label in zip(d.categories, d.labels or [], strict=True):
        y, m = (int(x) for x in label.split("/"))
        assert hijri.from_date(dt.date.fromisoformat(str(iso))) == (y, m, 1)


def test_year_boundary_is_the_hijri_one_not_the_gregorian_one() -> None:
    d = line(DAYS, "year")
    assert d.labels == ["1446", "1447"] and d.series[0]["values"] == [7.0, 8.0]


def test_quarters_and_days() -> None:
    q = line(DAYS, "quarter")  # Ramadan is month 9 (Q3), Shawwal month 10 (Q4), Muharram 1447 is Q1 of the next year
    assert q.labels == ["1446-Q3", "1446-Q4", "1447-Q1"] and q.series[0]["values"] == [3.0, 4.0, 8.0]
    days = line(DAYS, "day")
    assert days.labels == ["1446/09/01", "1446/09/30", "1446/10/03", "1447/01/01"]
    assert days.categories == sorted(days.categories)  # chronological


def test_text_dates_in_hijri_are_read_in_any_digit_script_and_bad_ones_are_counted() -> None:
    f = pl.DataFrame({"d": ["۱۴۴۶/۰۹/۳۰", "1446/10/03", "1446/13/01", "oops", ""], "v": [1.0, 2.0, 4.0, 8.0, 16.0]})
    d = line(f, "day")
    assert d.labels == ["1446/09/30", "1446/10/03"] and d.series[0]["values"] == [1.0, 2.0]
    notes = {n.code: n.params for n in d.notes}
    assert notes["dates_unreadable"]["count"] == 2 and notes["rows_excluded"]["reason"] == "empty_date"


def test_dates_before_the_calendar_begins_are_reported_not_drawn_in_the_wrong_year() -> None:
    f = pl.DataFrame({"d": [dt.date(300, 1, 1), dt.date(2025, 3, 30)], "v": [1.0, 2.0]})
    d = line(f, "month")
    assert d.labels == ["1446/09"] and {n.code for n in d.notes} == {"dates_unreadable"}


def test_the_contract_accepts_it_and_still_defaults_to_gregorian() -> None:
    assert ChartTime(calendar="hijri").calendar == "hijri" and ChartTime().calendar == "gregorian"
