"""An empty cell can carry a look (fill, bold ...), also in an area nothing was ever written to."""
from __future__ import annotations

from gridora_engine.model.sheet import SheetStore, StoreBudget
from gridora_engine.model.values import EMPTY


def test_empty_cell_keeps_its_style() -> None:
    store = SheetStore(StoreBudget(10_000_000, 1_000_000))
    store.put(500, 7, EMPTY, 0.0, 3)  # fresh area
    assert store.get(500, 7) == (EMPTY, 0.0, 3)
    store.put(501, 7, EMPTY, 0.0, 4)  # same chunk, still empty
    assert store.get(501, 7)[2] == 4
    store.put(501, 7, EMPTY, 0.0, 0)
    assert store.get(501, 7)[2] == 0
    store.put(900, 9, EMPTY, 0.0, 0)  # nothing to keep: no chunk is made
    assert store.get(900, 9) == (EMPTY, 0.0, 0)
