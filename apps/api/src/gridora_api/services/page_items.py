"""Things laid over a sheet (shapes, text boxes, sparklines) are saved as a whole list.

`rev` names the list a client has seen; a save based on an older one is refused instead of
silently throwing away what another tab saved in between. Every change is a history entry
(a `page_items` delta holding only what differs), so undo and redo work on these too.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from typing import Any, Literal, cast

from gridora_contracts.models import PageItemChange, PageItemsDelta
from pydantic import BaseModel

from ..core.errors import DomainError
from ..db.models import WorkbookRow

Kind = Literal["shapes", "text_boxes", "sparklines"]


def rev_of(items: Sequence[BaseModel]) -> str:
    raw = json.dumps([x.model_dump(mode="json") for x in items], sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def check_rev(base_rev: str | None, current: Sequence[BaseModel]) -> None:
    """`base_rev` is optional: without it the last save wins (older clients)."""
    if base_rev is not None and base_rev != rev_of(current):
        raise DomainError("version_conflict")


def diff(
    sheet_id: str, what: Kind, old: list[dict[str, Any]], new: list[dict[str, Any]]
) -> PageItemsDelta | None:
    """What a save changes, or None. Items are matched by their id."""
    before = {x["id"]: x for x in old}
    after = {x["id"]: x for x in new}
    if len(after) != len(new):
        raise DomainError("validation_failed", "Two items have the same id.")
    changed = []
    for key, x in after.items():
        was = before.get(key)
        if was is None or was == x:
            continue
        fields = [f for f in x if was.get(f) != x[f]]
        changed.append(
            PageItemChange(
                id=key,
                before={f: was.get(f) for f in fields},
                after={f: x[f] for f in fields},
            )
        )
    removed = [(i, x) for i, x in enumerate(old) if x["id"] not in after]
    added = [(i, x) for i, x in enumerate(new) if x["id"] not in before]
    if not (changed or removed or added):
        return None
    return PageItemsDelta(
        sheet_id=sheet_id, what=what, removed=removed, added=added, changed=changed
    )


def stored(row: WorkbookRow, what: str, sheet_id: str) -> list[dict[str, Any]]:
    """The sheet's items as kept (without their sheet_id)."""
    raw = cast("list[dict[str, Any]]", row.meta_json.get(what, []))
    return [
        {k: v for k, v in x.items() if k != "sheet_id"} for x in raw if x["sheet_id"] == sheet_id
    ]


def put(row: WorkbookRow, what: str, sheet_id: str, items: list[dict[str, Any]]) -> None:
    raw = cast("list[dict[str, Any]]", row.meta_json.get(what, []))
    others = [x for x in raw if x["sheet_id"] != sheet_id]
    meta = dict(row.meta_json)
    meta[what] = [*others, *({**x, "sheet_id": sheet_id} for x in items)]
    row.meta_json = meta  # reassign: SQLAlchemy does not see in-place JSON mutation


def apply(row: WorkbookRow, delta: PageItemsDelta, *, undo: bool) -> None:
    """Redo (or undo) one change on the workbook's metadata."""
    take = delta.added if undo else delta.removed
    give = delta.removed if undo else delta.added
    gone = {x["id"] for _i, x in take}
    values = {c.id: (c.before if undo else c.after) for c in delta.changed}
    items = [
        {**x, **values.get(x["id"], {})}
        for x in stored(row, delta.what, delta.sheet_id)
        if x["id"] not in gone
    ]
    for i, x in sorted(give, key=lambda p: p[0]):
        items.insert(i, x)
    put(row, delta.what, delta.sheet_id, items)
