"""Paste only the look of cells: each cell keeps its own format, in the same order."""

from __future__ import annotations

from .conftest import Session
from .e2e_kit import Doc


def _rng(d: Doc, r0: int, c0: int, r1: int, c1: int) -> dict[str, object]:
    return {"sheet_id": d.sheet, "r0": r0, "c0": c0, "r1": r1, "c1": c1}


def test_look_is_copied_cell_by_cell_and_tiled(user: Session, kind: str) -> None:
    d = Doc(user, kind)
    if kind == "stub":
        return
    seq = d.edit(
        [{"r": r, "c": c, "value": {"k": "num", "n": 1 + r}} for r in range(8) for c in range(4)]
    ).json()["data"]["history_entry"]["seq"]
    base = f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}"
    # A1 bold + blue, A2 italic: two different looks
    r = user.post(
        f"{base}/format",
        json={
            "base_seq": seq,
            "range": _rng(d, 0, 0, 0, 0),
            "change": {"bold": True, "fill_color": "#1F4E79"},
        },
    )
    seq = r.json()["data"]["history_entry"]["seq"]
    r = user.post(
        f"{base}/format",
        json={"base_seq": seq, "range": _rng(d, 1, 0, 1, 0), "change": {"italic": True}},
    )
    seq = r.json()["data"]["history_entry"]["seq"]
    # source A1:A2 onto C1:C4 (a multiple: tiled twice)
    r = user.post(
        f"{base}/paste-format",
        json={"base_seq": seq, "source": _rng(d, 0, 0, 1, 0), "target": _rng(d, 0, 2, 3, 2)},
    )
    assert r.status_code == 200, r.text
    cells = {(c["r"], c["c"]): c for c in r.json()["data"]["cells"]}
    s = {k: v.get("s") for k, v in cells.items() if k[1] == 2}
    assert s[(0, 2)] == s[(2, 2)] and s[(1, 2)] == s[(3, 2)] and s[(0, 2)] != s[(1, 2)]
    assert cells[(0, 2)]["v"]["n"] == 1  # the value stays
    assert len(d.history().json()["data"]) >= 3  # one history entry for the paste
