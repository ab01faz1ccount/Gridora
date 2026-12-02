"""Rename and delete of a file card (a file and every version saved from it)."""

from __future__ import annotations

from .conftest import Session
from .e2e_kit import Doc


def test_rename_keeps_the_format_and_updates_the_workbook(alice: Session) -> None:
    d = Doc(alice, "stub", name="old.csv")
    fid = d.ids["file"]
    r = d.s.patch(f"/api/v1/files/{fid}", json={"name": "گزارش فروش"})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["display_name"] == "گزارش فروش.csv"
    assert d.s.get(f"/api/v1/workbooks/{d.wb}").json()["data"]["name"] == "گزارش فروش.csv"
    assert d.s.patch(f"/api/v1/files/{fid}", json={"name": "  "}).status_code in (400, 422)


def test_delete_needs_confirmation_and_removes_the_workbook(alice: Session) -> None:
    d = Doc(alice, "stub", name="gone.csv")
    fid = d.ids["file"]
    assert d.s.delete(f"/api/v1/files/{fid}").status_code == 409
    assert d.s.delete(f"/api/v1/files/{fid}?confirm=true").status_code == 204
    assert d.s.get(f"/api/v1/workbooks/{d.wb}").status_code == 404
    ws = d.s.get("/api/v1/workspaces").json()["data"][0]["id"]
    assert d.s.get(f"/api/v1/workspaces/{ws}/files").json()["data"] == []
    assert d.s.delete(f"/api/v1/files/{fid}?confirm=true").status_code == 404


def test_other_users_cannot_rename_or_delete(alice: Session, bob: Session) -> None:
    d = Doc(alice, "stub", name="mine.csv")
    fid = d.ids["file"]
    assert bob.patch(f"/api/v1/files/{fid}", json={"name": "x"}).status_code == 404
    assert bob.delete(f"/api/v1/files/{fid}?confirm=true").status_code == 404
