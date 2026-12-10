"""Header filter endpoints: the stub engine reports 'not supported'."""

from __future__ import annotations

from .conftest import Session
from .e2e_kit import Doc

CSV = b"City,Sales\nTehran,10\nShiraz,20\ntehran,30\nTabriz,40\n"
SPEC = {
    "range": {"r0": 0, "c0": 0, "r1": 4, "c1": 1},
    "columns": {"0": {"keys": [["t:tehran", "Tehran"]], "exclude": False}},
}


def url(d: Doc, tail: str = "filter") -> str:
    return f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}/{tail}"


def test_filter_set_read_values_clear_and_no_history(user: Session, kind: str) -> None:
    d = Doc(user, kind, CSV)
    if kind == "stub":
        assert user.get(url(d)).status_code == 409
        return
    assert user.get(url(d)).json()["data"] == {"filter": None, "hidden": []}
    assert user.get(url(d, "current-region?r=1&c=0")).json()["data"] == {
        "r0": 0,
        "c0": 0,
        "r1": 4,
        "c1": 1,
    }
    r = user.put(url(d), json={"filter": SPEC})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["hidden"] == [[2, 2], [4, 4]]
    assert user.get(url(d)).json()["data"]["hidden"] == [[2, 2], [4, 4]]
    vals = user.get(url(d, "filter/values?col=0")).json()["data"]["entries"]
    assert [(e["label"], e["selected"]) for e in vals] == [
        ("Shiraz", False),
        ("Tabriz", False),
        ("Tehran", True),
    ]
    assert d.history().json()["data"] == []  # a view, nothing to undo
    r = user.put(url(d), json={"filter": None})
    assert r.json()["data"] == {"filter": None, "hidden": []}


def test_filter_survives_the_working_copy_being_rebuilt(user: Session, kind: str, eapp) -> None:  # noqa: ANN001
    if kind == "stub":
        return
    d = Doc(user, kind, CSV)
    user.put(url(d), json={"filter": SPEC})
    assert eapp.state.copies.is_open(d.wb)
    eapp.state.copies.drop(d.wb)  # as after a restart: reopened from the file
    assert not eapp.state.copies.is_open(d.wb)
    assert user.get(url(d)).json()["data"]["hidden"] == [[2, 2], [4, 4]]


def test_bad_spec_and_unknown_sheet(user: Session, kind: str) -> None:
    d = Doc(user, kind, CSV)
    if kind == "stub":
        return
    bad = {"range": {"r0": 3, "c0": 0, "r1": 1, "c1": 1}}
    assert user.put(url(d), json={"filter": bad}).status_code == 400
    assert user.get(f"/api/v1/workbooks/{d.wb}/sheets/nope/filter").status_code == 404


def test_filter_after_deleting_a_row_just_works(user: Session, kind: str) -> None:
    """It used to answer 409 'save first, then filter' (and saving did not help)."""
    if kind == "stub":
        return
    d = Doc(user, kind, CSV)
    r = user.post(
        f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}/structure",
        json={"base_seq": 0, "axis": "row", "op": "delete", "at": 4, "count": 1},
    )
    assert r.status_code == 200, r.text
    spec = {**SPEC, "range": {"r0": 0, "c0": 0, "r1": 3, "c1": 1}}
    r = user.put(url(d), json={"filter": spec})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["hidden"] == [[2, 2]]
