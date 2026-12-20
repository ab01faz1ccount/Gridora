"""Shapes and pictures laid over a sheet."""

from __future__ import annotations

from types import SimpleNamespace

from gridora_api.services.price_links import shift

from .conftest import Session
from .e2e_kit import Doc

PNG = (
    "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAA"
    "AfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
)
RECT = {"id": "a1", "kind": "rect", "r": 2, "c": 1, "w": 120, "h": 80, "fill": "#ffeeaa"}


def _url(d: Doc) -> str:
    return f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}/shapes"


def test_shapes_and_pictures_are_saved_and_replaced(user: Session, kind: str) -> None:
    d = Doc(user, kind)
    if kind == "stub":
        return
    assert user.get(_url(d)).json()["data"]["shapes"] == []
    pic = {"id": "p1", "kind": "picture", "r": 0, "c": 0, "data": PNG}
    assert user.put(_url(d), json={"shapes": [RECT, pic]}).status_code == 200
    got = user.get(_url(d)).json()["data"]["shapes"]
    assert [x["kind"] for x in got] == ["rect", "picture"] and got[1]["data"] == PNG
    assert user.put(_url(d), json={"shapes": []}).status_code == 200
    assert user.get(_url(d)).json()["data"]["shapes"] == []


def test_a_bad_shape_is_refused(user: Session, kind: str) -> None:
    d = Doc(user, kind)
    if kind == "stub":
        return
    bad = (
        {**RECT, "kind": "star"},
        {**RECT, "stroke": "blue"},
        {**RECT, "data": PNG},  # only a picture carries data
        {"id": "p", "kind": "picture", "r": 0, "c": 0},  # a picture needs data
        {"id": "p", "kind": "picture", "r": 0, "c": 0, "data": "data:text/html;base64,PGI+"},
        {
            "id": "p",
            "kind": "picture",
            "r": 0,
            "c": 0,
            "data": "data:image/svg+xml;base64,PHN2Zz4=",
        },
    )
    for x in bad:
        assert user.put(_url(d), json={"shapes": [x]}).status_code == 400, x


def test_pictures_that_are_too_big_together_are_refused(user: Session, kind: str) -> None:
    d = Doc(user, kind)
    if kind == "stub":
        return
    big = "data:image/png;base64," + "A" * 440_000
    items = [{"id": f"p{i}", "kind": "picture", "r": 0, "c": 0, "data": big} for i in range(8)]
    assert user.put(_url(d), json={"shapes": items}).status_code == 400


def test_shapes_follow_rows_and_stay_when_their_row_is_deleted() -> None:
    row = SimpleNamespace(
        meta_json={"shapes": [{"sheet_id": "s", "r": 4, "c": 0}, {"sheet_id": "s", "r": 6, "c": 0}]}
    )
    shift(row, "s", "row", "insert", 2, 1, undo=False)  # type: ignore[arg-type]
    assert [x["r"] for x in row.meta_json["shapes"]] == [5, 7]
    shift(row, "s", "row", "delete", 5, 1, undo=False)  # type: ignore[arg-type]
    assert [x["r"] for x in row.meta_json["shapes"]] == [5, 6]
