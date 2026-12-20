"""A formula that returns a block fills the cells below it (like Excel 365), through the API."""

from __future__ import annotations

from .conftest import Session
from .e2e_kit import Doc


def test_a_typed_array_expression_fills_the_cells_below(user: Session, kind: str) -> None:
    d = Doc(user, kind)
    if kind == "stub":
        return
    seq = d.edit([{"r": r, "c": 4, "value": {"k": "num", "n": r + 1}} for r in range(3)])
    seq = seq.json()["data"]["history_entry"]["seq"]
    got = d.edit([{"r": 0, "c": 5, "formula": "=E1:E3*2"}], base_seq=seq)
    assert got.status_code == 200, got.text
    cells = d.cells()
    assert [cells[(r, 5)]["n"] for r in range(3)] == [2.0, 4.0, 6.0]
