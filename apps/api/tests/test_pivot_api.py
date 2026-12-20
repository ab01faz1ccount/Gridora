"""Pivot reports: saved definitions and refresh."""

from __future__ import annotations

from .conftest import Session
from .e2e_kit import Doc

PV = {
    "id": "p1",
    "name": "t",
    "r0": 0,
    "c0": 0,
    "r1": 4,
    "c1": 2,
    "out_r": 0,
    "out_c": 5,
    "rows": [{"field": 0}],
    "cols": [{"field": 1}],
    "values": [{"field": 2, "fn": "sum"}],
}


def _u(d: Doc, tail: str) -> str:
    return f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}/{tail}"


def _fill(user: Session, d: Doc) -> None:
    rows = [["city", "kind", "n"], ["T", "a", 1], ["S", "a", 4], ["T", "a", 8], ["T", "b", 2]]
    edits = []
    for r, line in enumerate(rows):
        for c, v in enumerate(line):
            val = {"k": "num", "n": v} if isinstance(v, int) else {"k": "str", "s": v}
            edits.append({"r": r, "c": c, "value": val})
    res = user.patch(_u(d, "cells"), json={"base_seq": 0, "edits": edits})
    assert res.status_code == 200, res.text


def test_pivot_is_saved_fields_listed_and_refresh_writes_only_changes(
    user: Session, kind: str
) -> None:
    d = Doc(user, kind)
    if kind == "stub":
        return
    _fill(user, d)
    assert user.put(_u(d, "pivots"), json={"pivots": [PV]}).status_code == 200
    f = user.post(_u(d, "pivots/fields"), json={"r0": 0, "c0": 0, "r1": 4, "c1": 2}).json()["data"]
    assert [x["name"] for x in f["fields"]] == ["city", "kind", "n"]
    assert [x["kind"] for x in f["fields"]] == ["text", "text", "number"]
    assert f["fields"][0]["labels"] == ["S", "T"]
    r = user.post(_u(d, "pivots/p1/refresh"), json={"base_seq": 1}).json()["data"]
    assert r["changed"] is True
    assert (r["pivot"]["out_r1"], r["pivot"]["out_c1"]) == (3, 8)
    cells = {(c["r"], c["c"]): c["v"] for c in r["result"]["cells"]}
    assert cells[(0, 5)]["s"] == "city" and cells[(1, 5)]["s"] == "S"
    assert cells[(2, 6)]["n"] == 9.0 and cells[(3, 8)]["n"] == 15.0
    seq = r["result"]["history_entry"]["seq"]
    again = user.post(_u(d, "pivots/p1/refresh"), json={"base_seq": seq}).json()["data"]
    assert again["changed"] is False  # nothing differs: no new history entry
    # the source changes, the table follows
    user.patch(
        _u(d, "cells"),
        json={"base_seq": seq, "edits": [{"r": 2, "c": 2, "value": {"k": "num", "n": 40}}]},
    )
    third = user.post(_u(d, "pivots/p1/refresh"), json={"base_seq": seq + 1}).json()["data"]
    assert third["changed"] is True


def test_pivot_result_cannot_overlap_its_source(user: Session, kind: str) -> None:
    d = Doc(user, kind)
    if kind == "stub":
        return
    bad = {**PV, "out_c": 1}
    assert user.put(_u(d, "pivots"), json={"pivots": [bad]}).status_code == 400
    assert (
        user.put(
            _u(d, "pivots"),
            json={"pivots": [{**PV, "rows": [{"field": 0}], "cols": [{"field": 0}]}]},
        ).status_code
        == 400
    )
