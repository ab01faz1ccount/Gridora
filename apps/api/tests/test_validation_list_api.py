"""Pick-from-list rules on whole columns and rows, and the errors a bad list gives."""

from __future__ import annotations

from typing import Any

from .conftest import Session
from .e2e_kit import Doc

CSV = b"Name,Sex\nAli,\nSara,\n"
MAX_ROW = 1_048_575


def put(user: Session, d: Doc, range_: dict[str, int], items: list[str]) -> Any:
    rule = {
        "kind": "list",
        "items": items,
        "ranges": [{"sheet_id": d.sheet, **range_}],
        "allow_blank": True,
        "show_dropdown": True,
        "show_error": True,
        "error": None,
        "error_style": "stop",
        "editable": True,
    }
    return user.put(
        f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}/validations",
        json={"base_seq": 0, "range": {"sheet_id": d.sheet, **range_}, "validation": rule},
    )


def test_whole_column_list_covers_rows_added_later(user: Session, kind: str) -> None:
    d = Doc(user, kind, CSV)
    if kind == "stub":
        return
    r = put(user, d, {"r0": 0, "c0": 1, "r1": MAX_ROW, "c1": 1}, ["مرد", "زن"])
    assert r.status_code == 200, r.text
    rules = user.get(f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}/validations").json()["data"][
        "validations"
    ]
    assert rules[0]["items"] == ["مرد", "زن"]
    assert rules[0]["ranges"][0]["r1"] == MAX_ROW


def test_whole_row_list(user: Session, kind: str) -> None:
    d = Doc(user, kind, CSV)
    if kind == "stub":
        return
    r = put(user, d, {"r0": 1, "c0": 0, "r1": 1, "c1": 16_383}, ["yes", "no"])
    assert r.status_code == 200, r.text


def test_an_item_with_a_comma_is_refused_with_a_reason(user: Session, kind: str) -> None:
    d = Doc(user, kind, CSV)
    if kind == "stub":
        return
    r = put(user, d, {"r0": 1, "c0": 1, "r1": 2, "c1": 1}, ["مرد,زن"])
    assert r.status_code == 400
    assert r.json()["error"]["details"][0]["code"] == "validation.bad_items"
