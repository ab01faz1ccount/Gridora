"""Charts through the API: a copied sheet brings them, inserted rows move them (real engine)."""

from __future__ import annotations

from .conftest import Session
from .e2e_kit import Doc


def test_copy_insert_undo(user: Session, kind: str) -> None:
    if kind == "stub":
        return
    d = Doc(user, kind)
    sheet = user.get(f"/api/v1/workbooks/{d.wb}").json()["data"]["sheets"][0]["id"]
    area = {"sheet_id": sheet, "r0": 0, "c0": 0, "r1": 2, "c1": 1}
    source = {"kind": "sheet_range", "range": area}
    spec = {
        "document_id": d.wb,
        "type": "bar",
        "source": source,
        "series": [{"value_col": 1, "category_col": 0}],
    }
    url = f"/api/v1/documents/{d.wb}/charts"
    assert user.post(url, json=spec).status_code == 201

    def ranges() -> list[tuple[str, int, int]]:
        got = user.get(url).json()["data"]
        areas = [c["source"]["range"] for c in got]
        return sorted((a["sheet_id"], a["r0"], a["r1"]) for a in areas)

    r = d.s.post(
        f"/api/v1/workbooks/{d.wb}/sheet-ops",
        json={"base_seq": 0, "op": "copy", "sheet_id": sheet, "name": "Copy"},
    )
    assert r.status_code == 200, r.text
    copy = r.json()["data"]["sheet_id"]
    assert ranges() == sorted([(sheet, 0, 2), (copy, 0, 2)])

    r = d.s.post(
        f"/api/v1/workbooks/{d.wb}/sheets/{sheet}/structure",
        json={"base_seq": 1, "axis": "row", "op": "insert", "at": 0, "count": 2},
    )
    assert r.status_code == 200, r.text
    assert ranges() == sorted([(sheet, 2, 4), (copy, 0, 2)])

    assert user.post(f"/api/v1/documents/{d.wb}/undo").status_code == 200
    assert user.post(f"/api/v1/documents/{d.wb}/undo").status_code == 200
    assert ranges() == [(sheet, 0, 2)]
    assert user.post(f"/api/v1/documents/{d.wb}/redo").status_code == 200
    assert ranges() == sorted([(sheet, 0, 2), (copy, 0, 2)])
