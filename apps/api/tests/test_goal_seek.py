"""Goal Seek: finds the input for a goal and leaves the sheet untouched."""

from __future__ import annotations

from .conftest import Session
from .e2e_kit import Doc


def _seek(d: Doc, user: Session, **over: object) -> object:
    body = {
        "sheet_id": d.sheet,
        "target": {"r": 0, "c": 5},
        "goal": 10.0,
        "changing": {"r": 0, "c": 4},
    }
    return user.post(f"/api/v1/workbooks/{d.wb}/goal-seek", json={**body, **over})


def _prepare(d: Doc) -> None:
    two = {"k": "num", "n": 2}
    d.edit([{"r": 0, "c": 4, "value": two}, {"r": 0, "c": 5, "formula": "=E1*3+1"}])


def test_goal_seek_finds_the_input_and_leaves_the_sheet_as_it_was(user: Session, kind: str) -> None:
    d = Doc(user, kind)
    if kind == "stub":
        return
    _prepare(d)
    before = d.cells()
    r = _seek(d, user)
    assert r.status_code == 200, r.text  # type: ignore[attr-defined]
    got = r.json()["data"]  # type: ignore[attr-defined]
    assert got["found"] is True and abs(got["value"] - 3.0) < 1e-6
    assert abs(got["result"] - 10.0) < 1e-6
    assert d.cells() == before  # the input cell is back to 2 and the formula to 7


def test_goal_seek_refuses_a_bad_choice_of_cells(user: Session, kind: str) -> None:
    d = Doc(user, kind)
    if kind == "stub":
        return
    _prepare(d)
    assert _seek(d, user, changing={"r": 0, "c": 5}).status_code == 400  # type: ignore[attr-defined]
    assert _seek(d, user, target={"r": 0, "c": 4}).status_code == 400  # type: ignore[attr-defined]
    assert _seek(d, user, sheet_id="nope").status_code == 404  # type: ignore[attr-defined]


def test_goal_seek_says_so_when_the_goal_cannot_be_reached(user: Session, kind: str) -> None:
    d = Doc(user, kind)
    if kind == "stub":
        return
    two = {"k": "num", "n": 2}
    d.edit([{"r": 0, "c": 4, "value": two}, {"r": 0, "c": 5, "formula": "=E1*0+5"}])
    got = _seek(d, user, goal=9.0).json()["data"]  # type: ignore[attr-defined]
    assert got["found"] is False
