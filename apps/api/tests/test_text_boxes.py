"""Text boxes laid over a sheet."""

from __future__ import annotations

from types import SimpleNamespace

from gridora_api.services.price_links import shift

from .conftest import Session
from .e2e_kit import Doc

BOX = {
    "id": "b1",
    "r": 2,
    "c": 1,
    "dx": 5,
    "dy": 3,
    "w": 220,
    "h": 70,
    "text": "یادداشت",
    "size": 16,
    "bold": True,
    "color": "#cc0000",
}


def _url(d: Doc) -> str:
    return f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}/text-boxes"


def test_boxes_are_saved_listed_and_replaced(user: Session, kind: str) -> None:
    d = Doc(user, kind)
    if kind == "stub":
        return
    assert user.get(_url(d)).json()["data"]["boxes"] == []
    assert user.put(_url(d), json={"boxes": [BOX]}).status_code == 200
    got = user.get(_url(d)).json()["data"]["boxes"]
    assert got[0]["text"] == "یادداشت" and got[0]["bold"] is True
    assert user.put(_url(d), json={"boxes": []}).status_code == 200
    assert user.get(_url(d)).json()["data"]["boxes"] == []


def test_a_bad_box_is_refused(user: Session, kind: str) -> None:
    d = Doc(user, kind)
    if kind == "stub":
        return
    assert user.put(_url(d), json={"boxes": [{**BOX, "color": "red"}]}).status_code == 400
    assert user.put(_url(d), json={"boxes": [{**BOX, "w": 5}]}).status_code == 400


def test_boxes_follow_rows_and_stay_when_their_row_is_deleted() -> None:
    row = SimpleNamespace(
        meta_json={
            "text_boxes": [{"sheet_id": "s", "r": 4, "c": 0}, {"sheet_id": "s", "r": 6, "c": 0}]
        }
    )
    shift(row, "s", "row", "insert", 2, 1, undo=False)  # type: ignore[arg-type]
    assert [x["r"] for x in row.meta_json["text_boxes"]] == [5, 7]
    shift(row, "s", "row", "delete", 5, 1, undo=False)  # type: ignore[arg-type]
    assert [x["r"] for x in row.meta_json["text_boxes"]] == [5, 6]
