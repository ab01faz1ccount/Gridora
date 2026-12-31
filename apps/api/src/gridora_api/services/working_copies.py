"""In-memory working copies of open workbooks (single process in v1).

A WorkbookHandle is owned by the engine and is not thread-safe, so every engine call on a document
runs under that document's threading lock (inside a worker thread, never on the event loop).
Locks are threading locks on purpose: they do not belong to any asyncio loop.

Eviction (LRU, capped by settings.max_open_workbooks) closes the handle; state is reconstructible
from the stored file (and, from PR 10 on, the replayed history), so eviction is safe.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, TypeVar

from gridora_contracts.models import Workbook
from gridora_contracts.protocols import WorkbookEngine, WorkbookHandle
from starlette.concurrency import run_in_threadpool

T = TypeVar("T")


@dataclass
class Entry:
    handle: WorkbookHandle
    workbook: Workbook
    # Sheet ids the API shows to clients ("public") -> the engine's ids for THIS working copy.
    # Needed because an engine may give new ids every time it imports the same file (the real engine
    # does: random uuids), while history deltas and URLs must keep referring to the first ones.
    sheet_map: dict[str, str] = field(default_factory=dict)
    lock: threading.Lock = field(default_factory=threading.Lock)
    last_used: float = field(default_factory=time.monotonic)
    visitor: bool = False  # opened only for share-link visitors: the first to be closed

    def to_engine(self, public_id: str) -> str:
        return self.sheet_map.get(public_id, public_id)

    def to_public(self, engine_id: str) -> str:
        for pub, eng in self.sheet_map.items():
            if eng == engine_id:
                return pub
        return engine_id


class WorkingCopies:
    def __init__(self, engine: WorkbookEngine, max_open: int) -> None:
        self.engine, self.max_open = engine, max_open
        self._entries: OrderedDict[str, Entry] = OrderedDict()
        self._guard = threading.Lock()  # protects _entries and _loading
        self._loading: dict[str, threading.Lock] = {}

    def __len__(self) -> int:
        with self._guard:
            return len(self._entries)

    def is_open(self, doc_id: str) -> bool:
        with self._guard:
            return doc_id in self._entries

    def put(
        self,
        doc_id: str,
        handle: WorkbookHandle,
        workbook: Workbook,
        sheet_map: dict[str, str] | None = None,
        visitor: bool = False,
    ) -> Entry:
        entry = Entry(handle, workbook, sheet_map=dict(sheet_map or {}), visitor=visitor)
        with self._guard:
            old = self._entries.pop(doc_id, None)
            self._entries[doc_id] = entry
            victims = self._pick_victims(keep=doc_id)
        if old is not None:
            self._close(old)
        for v in victims:
            self._close(v)
        return entry

    def _pick_victims(self, keep: str) -> list[Entry]:  # caller holds _guard
        out: list[Entry] = []
        # visitors' copies go first (oldest first): anonymous traffic takes one slot at most
        for key in sorted(self._entries, key=lambda k: not self._entries[k].visitor):
            if len(self._entries) <= self.max_open:
                break
            e = self._entries[key]
            if key == keep or e.lock.locked():  # new or in use: skip
                continue
            out.append(self._entries.pop(key))
        return out

    def _close(self, e: Entry) -> None:
        with e.lock:
            self.engine.close(e.handle)

    def drop(self, doc_id: str) -> None:
        with self._guard:
            e = self._entries.pop(doc_id, None)
        if e is not None:
            self._close(e)

    def get(self, doc_id: str) -> Entry | None:
        with self._guard:
            e = self._entries.get(doc_id)
            if e is not None:
                self._entries.move_to_end(doc_id)
                e.last_used = time.monotonic()
            return e

    def claim(self, doc_id: str) -> None:
        """A signed-in user opened it: it is no longer a visitors' copy."""
        with self._guard:
            e = self._entries.get(doc_id)
            if e is not None:
                e.visitor = False

    def load_blocking(
        self,
        doc_id: str,
        loader: Callable[[], tuple[WorkbookHandle, Workbook, dict[str, str]]],
        visitor: bool = False,
    ) -> Entry:
        """Return the open entry, loading it at most once even under concurrent callers.
        Runs in a worker thread (the loader parses a file)."""
        with self._guard:
            gate = self._loading.setdefault(doc_id, threading.Lock())
        with gate:
            existing = self.get(doc_id)
            if existing is not None:
                return existing
            handle, wb, sheet_map = loader()
            return self.put(doc_id, handle, wb, sheet_map, visitor)

    async def load(
        self,
        doc_id: str,
        loader: Callable[[], tuple[WorkbookHandle, Workbook, dict[str, str]]],
        visitor: bool = False,
    ) -> Entry:
        return await run_in_threadpool(self.load_blocking, doc_id, loader, visitor)

    async def call(self, entry: Entry, fn: Callable[..., T], *args: Any, **kw: Any) -> T:
        """Run an engine call on this document, serialized, off the event loop."""

        def locked() -> T:
            with entry.lock:
                return fn(*args, **kw)

        return await run_in_threadpool(locked)

    def close_all(self) -> None:
        with self._guard:
            entries = list(self._entries.values())
            self._entries.clear()
        for e in entries:
            self._close(e)
