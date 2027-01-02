"""Sort and duplicate removal take price links and sparklines along with their rows."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from gridora_contracts.models import Cell, CellPatchDelta, NumValue, Range

from gridora_api.services import row_moves

RNG = Range(sheet_id="s", r0=0, c0=0, r1=3, c1=1)


def num(r: int, c: int, n: float) -> Cell:
    return Cell(r=r, c=c, v=NumValue(n=n))


def rows(*values: float) -> row_moves.Rows:
    out: row_moves.Rows = {}
    for r, n in enumerate(values):
        row_moves._put(out, num(r, 0, n))
    return out


def book() -> Any:
    link = {"sheet_id": "s", "r": 0, "c": 0, "url": "a"}
    other = {"sheet_id": "s", "r": 0, "c": 5, "url": "outside"}
    spark = {"id": "k", "sheet_id": "s", "r": 0, "c": 6, "r0": 0, "r1": 0, "c0": 0, "c1": 1}
    return SimpleNamespace(meta_json={"price_links": [link, other], "sparklines": [spark]})


def delta(*cells: Cell) -> CellPatchDelta:
    return CellPatchDelta(sheet_id="s", before=[], after=list(cells))


def test_a_sort_moves_link_and_sparkline_and_undo_brings_them_back() -> None:
    row = book()
    original = {k: list(v) for k, v in row.meta_json.items()}
    sorted_ = delta(num(0, 0, 1), num(2, 0, 3))  # 3,2,1,4 -> 1,2,3,4
    out, _after = row_moves.record_moves(row, rows(3, 2, 1, 4), sorted_, RNG, "sort")
    assert [(x["r"], x["url"]) for x in row.meta_json["price_links"]] == [(2, "a"), (0, "outside")]
    spark = row.meta_json["sparklines"][0]
    assert (spark["r"], spark["r0"], spark["r1"]) == (2, 2, 2)
    row_moves.replay(row, out.sidecars, undo=True)
    assert sorted(row.meta_json["price_links"], key=str) == sorted(original["price_links"], key=str)
    assert row.meta_json["sparklines"] == original["sparklines"]
    row_moves.replay(row, out.sidecars, undo=False)
    assert row.meta_json["sparklines"][0]["r0"] == 2


def test_a_removed_duplicate_takes_its_link_with_it() -> None:
    row = book()
    row.meta_json["price_links"] = [{"sheet_id": "s", "r": 1, "c": 0, "url": "dup"}]
    before = rows(5, 7, 5, 9)
    row_moves._put(before, num(1, 1, 1))  # row 1 is the one that goes
    gone = delta(
        num(1, 0, 5), Cell(r=1, c=1), num(2, 0, 9), Cell(r=3, c=0)
    )  # rows 5/(7,1)/5/9 -> 5/5/9
    out, _after = row_moves.record_moves(row, before, gone, RNG, "remove_duplicates")
    assert row.meta_json["price_links"] == []
    row_moves.replay(row, out.sidecars, undo=True)
    assert row.meta_json["price_links"][0]["r"] == 1


def test_other_operations_leave_links_alone() -> None:
    row = book()
    out, after = row_moves.record_moves(row, rows(1, 2, 3, 4), delta(num(0, 0, 9)), RNG, "fill")
    assert out.sidecars == [] and after[0][0][1] != rows(1)[0][0][1]
