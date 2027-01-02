import time

import pytest

from gridora_api.services.pivot_report import (
    Day,
    Filter,
    Spec,
    TooLarge,
    ValueSpec,
    build,
    jalali,
)
from gridora_api.services.pivot_report import Field as F

HEAD = ["city", "kind", "n"]
BODY = [
    ["Tehran", "a", 1.0],
    ["Tehran", "b", 2.0],
    ["Shiraz", "a", 4.0],
    ["Tehran", "a", 8.0],
    [None, "b", 16.0],
]


def run(spec):
    return build(HEAD, BODY, spec, grand="Total", blank="(blank)")


def test_rows_cols_values_and_totals():
    t = run(Spec(rows=(F(0),), cols=(F(1),), values=(ValueSpec(2, "sum"),)))
    assert t[0] == ["city", "a", "b", "Total"]
    assert t[1] == ["Shiraz", 4.0, None, 4.0]
    assert t[2] == ["Tehran", 9.0, 2.0, 11.0]
    assert t[3] == ["(blank)", None, 16.0, 16.0]
    assert t[4] == ["Total", 13.0, 18.0, 31.0]


def test_no_column_field_and_count_avg():
    t = run(
        Spec(
            rows=(F(0),),
            cols=(),
            values=(ValueSpec(2, "count"), ValueSpec(2, "avg")),
            total_cols=False,
        )
    )
    assert t[0] == ["city", "n", "n", "Total / n", "Total / n"]
    assert t[2][1:3] == [3.0, 3.6667]


def test_filter_and_no_totals():
    t = run(
        Spec(
            rows=(F(0), F(1)),
            cols=(),
            values=(ValueSpec(2, "max"),),
            filters=(Filter(0, frozenset({"Tehran"})),),
            total_rows=False,
            total_cols=False,
        )
    )
    assert t == [["city", "kind", "n"], ["Tehran", "a", 8.0], ["Tehran", "b", 2.0]]


def test_numbers_sort_by_value():
    t = build(
        ["k", "v"],
        [[10.0, 1.0], [9.0, 1.0], [2.0, 1.0]],
        Spec(rows=(F(0),), cols=(), values=(ValueSpec(1),)),
        grand="T",
        blank="-",
    )
    assert [r[0] for r in t[1:4]] == ["2", "9", "10"]


def test_jalali_dates_and_grouping():
    assert jalali("2025-03-25") == (1404, 1, 5)
    assert jalali("2026-01-05") == (1404, 10, 15)
    assert jalali("2024-03-19") == (1402, 12, 29)
    assert jalali("2024-03-20") == (1403, 1, 1)
    body = [
        [Day("2025-03-25"), 1.0],
        [Day("2025-03-30"), 2.0],
        [Day("2025-06-25"), 4.0],
        [None, 8.0],
    ]
    t = build(
        ["d", "v"],
        body,
        Spec(
            rows=(F(0, "yearmonth"),),
            cols=(),
            values=(ValueSpec(1),),
            total_rows=False,
            total_cols=False,
        ),
        grand="T",
        blank="-",
    )
    assert t == [["d", "v"], ["1404/01", 3.0], ["1404/04", 4.0], ["-", 8.0]]


def test_names_and_rounding_and_plain_dates():
    body = [[Day("2025-03-25"), 1.0], [Day("2025-03-25"), 2.0], [Day("2025-03-25"), 2.0]]
    names = tuple(f"M{i}" for i in range(1, 13))
    t = build(
        ["d", "v"],
        body,
        Spec(
            rows=(F(0, "month"),),
            cols=(),
            values=(ValueSpec(1, "avg"),),
            total_rows=False,
            total_cols=False,
        ),
        grand="T",
        blank="-",
        months=names,
    )
    assert t[1] == ["01 M1", 1.6667]
    t = build(
        ["d", "v"],
        body,
        Spec(rows=(F(0),), cols=(), values=(ValueSpec(1),), total_rows=False, total_cols=False),
        grand="T",
        blank="-",
    )
    assert (
        t[1][0] == "1404/01/05"
    )  # a real date shows as Jalali; text that looks like a date stays as typed
    t = build(
        ["d", "v"],
        [["2025-03-25", 1.0]],
        Spec(rows=(F(0),), cols=(), values=(ValueSpec(1),), total_rows=False, total_cols=False),
        grand="T",
        blank="-",
    )
    assert t[1][0] == "2025-03-25"


def test_many_distinct_groups_are_quick_and_an_oversized_result_is_refused() -> None:
    body = [[str(i), 1.0] for i in range(40_000)]
    spec = Spec(rows=(F(0),), cols=(), values=(ValueSpec(1),))
    started = time.monotonic()
    table = build(["id", "n"], body, spec, grand="total", blank="-")
    assert time.monotonic() - started < 5 and table[-1] == ["total", 40_000.0, 40_000.0]
    with pytest.raises(TooLarge):
        build(["id", "n"], body, spec, grand="total", blank="-", max_cells=50_000)
