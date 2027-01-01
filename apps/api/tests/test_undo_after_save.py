"""Undoing a change the saved file holds must survive a rebuild (restart, eviction)."""

from __future__ import annotations

from typing import Any

import pytest

from .conftest import Session
from .e2e_kit import NUM, Doc, set_cell


class Book:
    def __init__(self, s: Session, kind: str, app: Any) -> None:
        if kind != "real":
            pytest.skip("saving (XLSX) needs the real engine")
        self.d, self.app, self.seq = Doc(s, kind), app, 0

    def _ok(self, r: Any) -> None:
        assert r.status_code == 200, r.text
        entry = r.json()["data"]["history_entry"]
        self.seq = entry["seq"]

    def set(self, n: int, col: int = 1) -> None:
        self._ok(self.d.edit([set_cell(1, col, NUM(n))], self.seq))

    def undo(self) -> None:
        r = self.d.undo()
        assert r.status_code == 200, r.text
        history = self.d.history().json()["data"]
        self.seq = max((e["seq"] for e in history if not e["undone"]), default=0)

    def redo(self) -> None:
        self._ok(self.d.redo())

    def save(self) -> None:
        r = self.d.s.post(f"/api/v1/workbooks/{self.d.wb}/save")
        assert r.status_code == 200, r.text

    def reopened(self) -> float:
        before = self.d.cells()
        self.app.state.copies.drop(self.d.wb)
        after = self.d.cells()
        assert after == before, "rebuilding changed the workbook"
        return float(after[(1, 1)]["n"])


def test_undo_of_a_saved_change_survives_a_rebuild(user: Session, kind: str, eapp: Any) -> None:
    b = Book(user, kind, eapp)
    b.set(10)
    b.set(20)
    b.save()
    b.undo()
    assert b.reopened() == 10
    b.undo()
    assert b.reopened() == 3  # the value of the imported file
    b.redo()
    assert b.reopened() == 10
    b.redo()
    assert b.reopened() == 20


def test_a_new_edit_after_undoing_a_saved_change(user: Session, kind: str, eapp: Any) -> None:
    b = Book(user, kind, eapp)
    b.set(10)
    b.save()
    b.undo()
    b.set(7, col=2)  # the undone entry can no longer be redone, but the file still holds it
    assert b.reopened() == 3
    assert len(b.d.history().json()["data"]) == 1
    assert b.d.redo().status_code == 409
    b.undo()
    assert b.reopened() == 3
    b.redo()
    b.save()  # the file is rewritten: nothing is left to take back
    assert b.reopened() == 3


def test_saving_after_an_undo_then_redo(user: Session, kind: str, eapp: Any) -> None:
    b = Book(user, kind, eapp)
    b.set(10)
    b.undo()
    b.save()  # the file does NOT hold the change
    assert b.reopened() == 3
    b.redo()
    assert b.reopened() == 10
    b.save()
    b.undo()
    assert b.reopened() == 3


def test_undoing_a_deleted_row_brings_back_what_lay_beside_it(
    user: Session, kind: str, eapp: Any
) -> None:
    if kind != "real":
        pytest.skip("inserting and deleting rows needs the real engine")
    d = Doc(user, kind)
    base = f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}"
    spark = {"id": "s", "r": 1, "c": 5, "r0": 1, "c0": 0, "r1": 1, "c1": 2}
    shape = {"id": "a", "kind": "rect", "r": 2, "c": 0, "w": 100, "h": 50}
    assert user.put(f"{base}/sparklines", json={"sparklines": [spark]}).status_code == 200
    assert user.put(f"{base}/shapes", json={"shapes": [shape]}).status_code == 200

    def beside() -> tuple[Any, Any]:
        a = user.get(f"{base}/sparklines").json()["data"]["sparklines"]
        b = user.get(f"{base}/shapes").json()["data"]["shapes"]
        return [(x["r"], x["r0"], x["r1"]) for x in a], [x["r"] for x in b]

    before = beside()
    body = {"base_seq": 2, "axis": "row", "op": "delete", "at": 1, "count": 2}
    r = user.post(f"{base}/structure", json=body)
    assert r.status_code == 200, r.text
    assert beside() == ([], [1])
    assert d.undo().status_code == 200
    assert beside() == before
    assert d.redo().status_code == 200
    assert beside() == ([], [1])


def test_an_expired_share_link_does_not_use_up_the_limit(
    user: Session, kind: str, eapp: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import UTC, datetime, timedelta

    from gridora_api.services import shares

    d = Doc(user, kind)
    monkeypatch.setattr(shares, "MAX_LINKS_PER_WORKBOOK", 1)
    url = f"/api/v1/workbooks/{d.wb}/shares"
    assert user.post(url, json={"expires_in_days": 1}).status_code in (200, 201)
    assert user.post(url, json={}).status_code == 400

    class Later(datetime):
        @classmethod
        def now(cls, tz: Any = None) -> datetime:  # type: ignore[override]
            return datetime.now(UTC) + timedelta(days=2)

    monkeypatch.setattr(shares, "datetime", Later)
    assert user.post(url, json={}).status_code in (200, 201)


def test_a_copied_sheet_takes_its_objects_along(user: Session, kind: str, eapp: Any) -> None:
    if kind != "real":
        pytest.skip("sheet operations need the real engine")
    d = Doc(user, kind)
    shape = {"id": "a", "kind": "rect", "r": 2, "c": 0, "w": 100, "h": 50}
    base = f"/api/v1/workbooks/{d.wb}/sheets"
    assert user.put(f"{base}/{d.sheet}/shapes", json={"shapes": [shape]}).status_code == 200
    r = user.post(
        f"/api/v1/workbooks/{d.wb}/sheet-ops",
        json={"base_seq": 1, "op": "copy", "sheet_id": d.sheet, "name": "copy"},
    )
    assert r.status_code == 200, r.text
    new = r.json()["data"]["history_entry"]["delta"]["sheet_id"]

    def shapes(sheet: str) -> list[str]:
        return [x["id"] for x in user.get(f"{base}/{sheet}/shapes").json()["data"]["shapes"]]

    assert shapes(new) == ["a"] and shapes(d.sheet) == ["a"]
    assert d.undo().status_code == 200
    assert shapes(d.sheet) == ["a"]
    assert d.redo().status_code == 200
    assert shapes(new) == ["a"]
