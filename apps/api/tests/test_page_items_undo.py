"""Shapes, text boxes and sparklines are undoable; Data Tables count against storage."""

from __future__ import annotations

from typing import Any

from .conftest import Session
from .e2e_kit import NUM, Doc, set_cell
from .test_tables_api import COLS, ROWS, _make, _ws, tuser  # noqa: F401 - the fixture


def _shape(i: str, **over: Any) -> dict[str, Any]:
    return {"id": i, "kind": "rect", "r": 0, "c": 0, **over}


def _head(d: Doc) -> int:
    entries = d.history().json()["data"]
    return max((e["seq"] for e in entries if not e["undone"]), default=0)


def test_shapes_boxes_and_sparklines_undo_and_redo(user: Session, kind: str) -> None:
    d = Doc(user, kind)
    base = f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}"

    def put(path: str, field: str, items: list[dict[str, Any]]) -> Any:
        r = user.put(f"{base}/{path}", json={field: items, "base_seq": _head(d)})
        assert r.status_code == 200, r.text
        return r.json()["data"]

    def ids(path: str = "shapes", field: str = "shapes") -> list[str]:
        return [x["id"] for x in user.get(f"{base}/{path}").json()["data"][field]]

    def shapes() -> list[dict[str, Any]]:
        return list(user.get(f"{base}/shapes").json()["data"]["shapes"])

    first = put("shapes", "shapes", [_shape("a"), _shape("b")])
    assert first["history_entry"]["delta"]["kind"] == "page_items"
    assert put("shapes", "shapes", [_shape("a"), _shape("b")])["history_entry"] is None
    moved = put("shapes", "shapes", [_shape("a", dx=50), _shape("b")])["history_entry"]
    change = moved["delta"]["changed"][0]
    assert change == {"id": "a", "before": {"dx": 0}, "after": {"dx": 50}}  # only what differs
    put("shapes", "shapes", [_shape("b")])

    assert d.undo().status_code == 200
    assert ids() == ["a", "b"] and shapes()[0]["dx"] == 50
    assert d.undo().status_code == 200
    assert shapes()[0]["dx"] == 0
    assert d.undo().status_code == 200
    assert ids() == []
    assert d.redo().status_code == 200
    assert d.redo().status_code == 200
    assert ids() == ["a", "b"] and shapes()[0]["dx"] == 50

    box = {"id": "t", "r": 0, "c": 0, "text": "x"}
    put("text-boxes", "boxes", [box])
    spark = {"id": "s", "r": 0, "c": 5, "r0": 1, "c0": 0, "r1": 1, "c1": 2}
    put("sparklines", "sparklines", [spark])
    assert d.undo().status_code == 200
    assert ids("sparklines", "sparklines") == [] and ids("text-boxes", "boxes") == ["t"]
    assert d.undo().status_code == 200
    assert ids("text-boxes", "boxes") == []

    stale = user.put(f"{base}/shapes", json={"shapes": [], "base_seq": 999})
    assert stale.status_code == 409 and ids() == ["a", "b"]


def test_cell_edits_still_work_after_the_copy_is_rebuilt(
    eapp: Any, user: Session, kind: str
) -> None:
    d = Doc(user, kind)
    base = f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}"
    assert user.put(f"{base}/shapes", json={"shapes": [_shape("a")]}).status_code == 200
    assert d.edit([set_cell(1, 1, NUM(7))], base_seq=1).status_code == 200
    eapp.state.copies.drop(d.wb)  # replaying the history must skip the drawing entry
    assert d.cells()[(1, 1)]["n"] == 7
    assert len(user.get(f"{base}/shapes").json()["data"]["shapes"]) == 1


def test_data_tables_count_against_storage(tuser: Session) -> None:  # noqa: F811
    ws = _ws(tuser)
    _make(tuser, ws)
    app = tuser.client.app
    app.state.settings.user_storage_bytes = 100  # the first table alone is bigger than this
    body = {"name": "U", "columns": COLS, "rows": ROWS}
    r = tuser.post(f"/api/v1/workspaces/{ws}/tables", json=body)
    assert r.status_code == 409, r.text
    assert r.json()["error"]["details"][0]["code"] == "quota.storage"
    assert len(tuser.get(f"/api/v1/workspaces/{ws}/tables").json()["data"]) == 1
    folders = list((app.state.settings.data_root / "users").glob("*/tables/*/*.parquet"))
    assert len(folders) == 1, "the refused table's files must be gone"
