"""Charts follow inserted and deleted rows / columns."""

from __future__ import annotations

from typing import Any

from gridora_api.services.chart_moves import REMOVED, moved_spec


def spec() -> dict[str, Any]:
    return {
        "source": {
            "kind": "sheet_range",
            "range": {"sheet_id": "s", "r0": 0, "c0": 1, "r1": 9, "c1": 3},
        },
        "series": [{"value_col": 2, "category_col": "name"}],
        "filters": [{"column": 1, "op": "is_not_empty"}],
        "options": {"column_types": {"2": "continuous"}},
        "placement": {"sheet_id": "s", "r": 12, "c": 0},
    }


def box(s: dict[str, Any]) -> tuple[int, int, int, int]:
    r = s["source"]["range"]
    return r["r0"], r["c0"], r["r1"], r["c1"]


def test_rows_inserted_above_move_the_range_and_the_chart() -> None:
    out = moved_spec(spec(), "s", "row", "insert", 0, 2)
    assert box(out) == (2, 1, 11, 3) and out["placement"]["r"] == 14
    assert moved_spec(spec(), "other", "row", "insert", 0, 2) == spec()


def test_deleted_rows_shrink_the_range_and_deleting_all_marks_it() -> None:
    assert box(moved_spec(spec(), "s", "row", "delete", 2, 3)) == (0, 1, 6, 3)
    assert moved_spec(spec(), "s", "row", "delete", 0, 10)[REMOVED] is True


def test_column_numbers_inside_the_range_are_renumbered() -> None:
    out = moved_spec(spec(), "s", "col", "insert", 2, 1)  # between the range's 1st and 2nd column
    assert box(out) == (0, 1, 9, 4)
    assert out["series"][0] == {"value_col": 3, "category_col": "name"}
    assert out["filters"][0]["column"] == 2
    assert out["options"]["column_types"] == {"3": "continuous"}


def test_deleting_a_column_the_chart_uses_marks_it_and_keeps_the_definition() -> None:
    out = moved_spec(spec(), "s", "col", "delete", 3, 1)  # position 2 of the range
    assert out[REMOVED] is True and out["series"] == spec()["series"]
