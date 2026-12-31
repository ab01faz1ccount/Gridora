"""The history limit must never lock a workbook: saving makes room again."""

from __future__ import annotations

import pytest

from gridora_api.services import history

from .conftest import Session
from .e2e_kit import NUM, Doc, set_cell


def test_a_full_history_is_trimmed_after_a_save(
    user: Session, kind: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    if kind != "real":
        pytest.skip("saving (XLSX) needs the real engine")
    monkeypatch.setattr(history, "MAX_HISTORY_ENTRIES", 4)
    d = Doc(user, kind)
    seq = 0
    for n in range(4):
        r = d.edit([set_cell(1, 1, NUM(n))], seq)
        assert r.status_code == 200, r.text
        seq = r.json()["data"]["history_entry"]["seq"]

    full = d.edit([set_cell(1, 1, NUM(100))], seq)  # nothing saved yet: nothing may be dropped
    assert full.status_code == 409
    assert full.json()["error"]["details"][0]["code"] == "history.full"
    assert len(d.history().json()["data"]) == 4

    assert user.post(f"/api/v1/workbooks/{d.wb}/save").status_code == 200
    r = d.edit([set_cell(1, 1, NUM(101))], seq)
    assert r.status_code == 200, r.text
    assert [e["seq"] for e in d.history().json()["data"]] == [5, 4, 3]  # only the oldest went
    assert d.cells()[(1, 1)] == NUM(101.0)
    assert d.undo().status_code == 200
    assert d.cells()[(1, 1)] == NUM(3.0)
