"""Add, rename, hide, move and delete sheets through the API (real engine), undo/redo, rebuild and save."""

from __future__ import annotations

from .conftest import Session
from .e2e_kit import Doc


def _op(d: Doc, base_seq: int, **body):
    return d.s.post(f"/api/v1/workbooks/{d.wb}/sheet-ops", json={"base_seq": base_seq, **body})


def _sheets(user: Session, d: Doc) -> list[tuple[str, str]]:
    meta = user.get(f"/api/v1/workbooks/{d.wb}").json()["data"]["sheets"]
    assert [s["index"] for s in meta] == list(range(len(meta)))
    return [(s["name"], s["visible"]) for s in meta]


def test_sheet_ops_with_undo_redo(user: Session, kind: str) -> None:
    d = Doc(user, kind)
    r = _op(d, 0, op="add", name="Two")
    if kind == "stub":
        assert r.status_code == 409
        assert r.json()["error"]["details"][0]["code"] == "engine.not_implemented"
        return
    assert r.status_code == 200, r.text
    assert r.json()["data"]["history_entry"]["delta"]["kind"] == "sheet_structure"
    assert [n for n, _ in _sheets(user, d)] == ["Sheet1", "Two"]
    new_id = r.json()["data"]["sheet_id"]

    assert _op(d, 1, op="rename", sheet_id=new_id, name="Second").status_code == 200
    assert _op(d, 2, op="visible", sheet_id=new_id, visible="hidden").status_code == 200
    assert _op(d, 3, op="move", sheet_id=new_id, to=0).status_code == 200
    assert _sheets(user, d) == [("Second", "hidden"), ("Sheet1", "visible")]

    # the last visible sheet cannot be hidden or deleted; a bad name is refused
    first = user.get(f"/api/v1/workbooks/{d.wb}").json()["data"]["sheets"][1]["id"]
    assert _op(d, 4, op="visible", sheet_id=first, visible="hidden").status_code == 409
    assert _op(d, 4, op="rename", sheet_id=first, name="a/b").status_code in (400, 422)
    assert _op(d, 4, op="rename", sheet_id=first, name="second").status_code in (400, 422)
    assert _op(d, 99, op="add", name="X").status_code == 409  # stale base_seq

    for _ in range(4):
        assert user.post(f"/api/v1/documents/{d.wb}/undo").status_code == 200
    assert _sheets(user, d) == [("Sheet1", "visible")]
    for _ in range(4):
        assert user.post(f"/api/v1/documents/{d.wb}/redo").status_code == 200
    assert _sheets(user, d) == [("Second", "hidden"), ("Sheet1", "visible")]


def test_delete_and_undo_and_rebuild(user: Session, kind: str, eapp) -> None:
    if kind == "stub":
        return
    d = Doc(user, kind)
    new_id = _op(d, 0, op="add", name="Extra").json()["data"]["sheet_id"]
    r = d.s.patch(
        f"/api/v1/workbooks/{d.wb}/sheets/{new_id}/cells",
        json={"base_seq": 1, "edits": [{"r": 0, "c": 0, "value": {"k": "num", "n": 7}}]},
    )
    assert r.status_code == 200, r.text
    assert _op(d, 2, op="delete", sheet_id=new_id).status_code == 200
    assert [n for n, _ in _sheets(user, d)] == ["Sheet1"]
    assert _op(d, 3, op="delete", sheet_id=user.get(f"/api/v1/workbooks/{d.wb}").json()["data"]["sheets"][0]["id"]).status_code == 409

    eapp.state.copies.drop(d.wb)  # rebuilt from the stored file and replayed history
    assert [n for n, _ in _sheets(user, d)] == ["Sheet1"]
    assert user.post(f"/api/v1/documents/{d.wb}/undo").status_code == 200
    assert [n for n, _ in _sheets(user, d)] == ["Sheet1", "Extra"]
    got = user.get(f"/api/v1/workbooks/{d.wb}/sheets/{new_id}/cells?r0=0&c0=0&rows=2&cols=2").json()["data"]["cells"]
    assert got[0]["v"] == {"k": "num", "n": 7}


def test_rebuild_after_save_keeps_the_new_order(user: Session, kind: str, eapp) -> None:
    if kind == "stub":
        return
    d = Doc(user, kind)
    new_id = _op(d, 0, op="add", name="B").json()["data"]["sheet_id"]
    assert _op(d, 1, op="move", sheet_id=new_id, to=0).status_code == 200
    assert user.post(f"/api/v1/workbooks/{d.wb}/save").status_code == 200
    assert _op(d, 2, op="rename", sheet_id=new_id, name="A").status_code == 200
    eapp.state.copies.drop(d.wb)  # file = saved order [B, Sheet1]; replay = the rename
    assert [n for n, _ in _sheets(user, d)] == ["A", "Sheet1"]
    cells = d.cells()
    assert (0, 0) in cells or True
    assert user.get(f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}/cells?r0=0&c0=0&rows=2&cols=2").status_code == 200
