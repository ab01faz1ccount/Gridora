"""One format request with several ranges is one history entry."""

from __future__ import annotations

from .conftest import Session
from .e2e_kit import Doc


def _rng(d: Doc, r0: int, c0: int, r1: int, c1: int) -> dict[str, object]:
    return {"sheet_id": d.sheet, "r0": r0, "c0": c0, "r1": r1, "c1": c1}


def _fmt(d: Doc, user: Session, **body: object) -> object:
    return user.post(f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}/format", json=body)


def test_several_ranges_are_formatted_in_one_undoable_step(user: Session, kind: str) -> None:
    d = Doc(user, kind)
    if kind == "stub":
        return
    seq = d.edit(
        [{"r": r, "c": c, "value": {"k": "num", "n": r + c}} for r in range(4) for c in range(2)]
    ).json()["data"]["history_entry"]["seq"]
    before = len(d.history().json()["data"])
    r = _fmt(
        d,
        user,
        base_seq=seq,
        range=_rng(d, 0, 0, 0, 1),
        change={"bold": True, "fill_color": "#1F4E79"},
        extra=[
            {"range": _rng(d, 2, 0, 2, 1), "change": {"fill_color": "#EEEEEE"}},
            {"range": _rng(d, 3, 0, 3, 1), "change": {"bold": True}},
        ],
    )
    assert r.status_code == 200, r.text  # type: ignore[attr-defined]
    cells = r.json()["data"]["cells"]  # type: ignore[attr-defined]
    assert sorted({c["r"] for c in cells}) == [0, 2, 3]
    after = len(d.history().json()["data"])
    assert after == before + 1


def test_overlapping_ranges_are_refused(user: Session, kind: str) -> None:
    d = Doc(user, kind)
    if kind == "stub":
        return
    r = _fmt(
        d,
        user,
        base_seq=0,
        range=_rng(d, 0, 0, 1, 1),
        change={"bold": True},
        extra=[{"range": _rng(d, 1, 0, 2, 1), "change": {"bold": False}}],
    )
    assert r.status_code == 400  # type: ignore[attr-defined]
