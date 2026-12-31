"""Things laid over a sheet (shapes, text boxes, sparklines) are saved as a whole list.

`rev` names the list a client has seen; a save based on an older one is refused instead of
silently throwing away what another tab saved in between.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence

from pydantic import BaseModel

from ..core.errors import DomainError


def rev_of(items: Sequence[BaseModel]) -> str:
    raw = json.dumps([x.model_dump(mode="json") for x in items], sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def check_rev(base_rev: str | None, current: Sequence[BaseModel]) -> None:
    """`base_rev` is optional: without it the last save wins (older clients)."""
    if base_rev is not None and base_rev != rev_of(current):
        raise DomainError("version_conflict")
