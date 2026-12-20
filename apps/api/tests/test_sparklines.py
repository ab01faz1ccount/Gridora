"""Sparklines: tiny charts drawn in a cell."""

from __future__ import annotations

from types import SimpleNamespace

from gridora_api.services.price_links import shift

from .conftest import Session
from .e2e_kit import Doc

SP = {
    "id": "s1",
    "r": 1,
    "c": 5,
    "r0": 1,
    "c0": 1,
    "r1": 1,
    "c1": 4,
    "kind": "column",
    "color": "#cc0000",
}


def _url(d: Doc) -> str:
    return f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}/sparklines"


def test_sparklines_are_saved_listed_and_replaced(user: Session, kind: str) -> None:
    d = Doc(user, kind)
    if kind == "stub":
        return
    assert user.get(_url(d)).json()["data"]["sparklines"] == []
    assert user.put(_url(d), json={"sparklines": [SP]}).status_code == 200
    got = user.get(_url(d)).json()["data"]["sparklines"]
    assert got[0]["kind"] == "column" and got[0]["c1"] == 4
    assert user.put(_url(d), json={"sparklines": []}).status_code == 200
    assert user.get(_url(d)).json()["data"]["sparklines"] == []


def test_a_bad_sparkline_is_refused(user: Session, kind: str) -> None:
    d = Doc(user, kind)
    if kind == "stub":
        return
    for bad in (
        {**SP, "kind": "pie"},
        {**SP, "r1": 3},  # a block, not a line
        {**SP, "c1": 0},  # runs backwards
        {**SP, "color": "red"},
    ):
        assert user.put(_url(d), json={"sparklines": [bad]}).status_code == 400


def _row(*items: dict[str, object]) -> SimpleNamespace:
    return SimpleNamespace(meta_json={"sparklines": [{"sheet_id": "s", **i} for i in items]})


def test_sparklines_follow_inserted_rows_and_columns() -> None:
    row = _row({"r": 1, "c": 5, "r0": 1, "c0": 1, "r1": 1, "c1": 4})
    shift(row, "s", "column", "insert", 3, 2, undo=False)  # type: ignore[arg-type]
    x = row.meta_json["sparklines"][0]
    assert (x["c"], x["c0"], x["c1"]) == (7, 1, 6)  # the range grew, its cell moved
    shift(row, "s", "row", "insert", 0, 1, undo=False)  # type: ignore[arg-type]
    x = row.meta_json["sparklines"][0]
    assert (x["r"], x["r0"], x["r1"]) == (2, 2, 2)


def test_sparklines_shrink_or_go_with_deleted_lines() -> None:
    row = _row({"r": 1, "c": 5, "r0": 1, "c0": 1, "r1": 1, "c1": 4})
    shift(row, "s", "column", "delete", 3, 1, undo=False)  # type: ignore[arg-type]
    x = row.meta_json["sparklines"][0]
    assert (x["c"], x["c0"], x["c1"]) == (4, 1, 3)
    shift(row, "s", "column", "delete", 4, 1, undo=False)  # its own cell  # type: ignore[arg-type]
    assert row.meta_json["sparklines"] == []
    row = _row({"r": 1, "c": 5, "r0": 1, "c0": 2, "r1": 1, "c1": 3})
    shift(row, "s", "column", "delete", 2, 2, undo=False)  # all its values  # type: ignore[arg-type]
    assert row.meta_json["sparklines"] == []
