"""Other things an opened xlsx file carries, read for display only (contract 0.24.0): cell comments (old notes and threaded
comments) and the workbooks the file links to. Nothing is written; the parts stay as they are in the package."""
from __future__ import annotations

from typing import Any

from ..package import xmlsafe
from ..package.parts import PackageModel, resolve_target
from .cellparse import parse_ref

_MAX_PART = 8 << 20
_MAX_COMMENTS = 5000
_MAX_TEXT = 4000


def _kind(t: str) -> str:
    return t.rsplit("/", 1)[-1]


def _targets(model: PackageModel, part: str, kind: str) -> list[str]:
    out: list[str] = []
    for rel in model.relationships(part):
        if rel.external or _kind(rel.type) != kind:
            continue
        try:
            actual = model.actual_name(resolve_target(part, rel.target))
        except Exception:  # noqa: BLE001, S112 - an escaping relationship is ignored (the importer has reported it)
            continue
        if actual:
            out.append(actual)
    return out


def _read(model: PackageModel, name: str) -> bytes | None:
    if name not in model.by_name or model.zin.by_name[name].file_size > _MAX_PART:
        return None
    return model.read(name)


def _legacy(model: PackageModel, part: str) -> list[tuple[str, str, str]]:
    """(cell, author, text) of an old-style comments part."""
    data = _read(model, part)
    if data is None:
        return []
    authors: list[str] = []
    out: list[tuple[str, str, str]] = []
    cur: dict[str, Any] = {}
    stack: list[str] = []
    buf: list[str] = []

    def start(name: str, a: dict[str, str]) -> None:
        n = xmlsafe.local(name)
        stack.append(n)
        buf.clear()
        if n == "comment":
            cur.clear()
            cur.update(ref=a.get("ref", ""), aid=int(a.get("authorId", "0") or 0), text=[])

    def chars(s: str) -> None:
        buf.append(s)

    def end(name: str) -> None:
        n = xmlsafe.local(name)
        if n == "author" and "authors" in stack:
            authors.append("".join(buf).strip())
        elif n == "t" and "comment" in stack and cur and "rPh" not in stack:
            cur["text"].append("".join(buf))
        elif n == "comment" and cur:
            aid = cur["aid"]
            out.append((cur["ref"], authors[aid] if 0 <= aid < len(authors) else "", "".join(cur["text"]).strip()))
            cur.clear()
        buf.clear()
        stack.pop()

    xmlsafe.parse(data, start=start, end=end, chars=chars, max_depth=model.zin.limits.max_xml_depth, deadline=model.zin.deadline)
    return out


def _persons(model: PackageModel) -> dict[str, str]:
    out: dict[str, str] = {}
    for name in model.by_name:
        if name.lower().startswith("xl/persons/") and name.lower().endswith(".xml"):
            data = _read(model, name)
            if data is None:
                continue

            def start(n: str, a: dict[str, str]) -> None:
                if xmlsafe.local(n) == "person" and "id" in a:
                    out[a["id"]] = a.get("displayName", "")

            xmlsafe.parse(data, start=start, max_depth=model.zin.limits.max_xml_depth, deadline=model.zin.deadline)
    return out


def _threaded(model: PackageModel, part: str, persons: dict[str, str]) -> list[tuple[str, str, str]]:
    """(cell, author, text) of the first comment of every thread, replies joined below it."""
    data = _read(model, part)
    if data is None:
        return []
    threads: dict[str, list[tuple[str, str]]] = {}
    cur: dict[str, Any] = {}
    buf: list[str] = []

    def start(name: str, a: dict[str, str]) -> None:
        n = xmlsafe.local(name)
        buf.clear()
        if n == "threadedComment":
            cur.clear()
            cur.update(ref=a.get("ref", ""), who=persons.get(a.get("personId", ""), ""), text="")

    def chars(s: str) -> None:
        buf.append(s)

    def end(name: str) -> None:
        n = xmlsafe.local(name)
        if n == "text" and cur:
            cur["text"] = "".join(buf).strip()
        elif n == "threadedComment" and cur:
            threads.setdefault(cur["ref"], []).append((cur["who"], cur["text"]))
            cur.clear()
        buf.clear()

    xmlsafe.parse(data, start=start, end=end, chars=chars, max_depth=model.zin.limits.max_xml_depth, deadline=model.zin.deadline)
    return [(ref, items[0][0], "\n".join(f"{w}: {t}" if i else t for i, (w, t) in enumerate(items))) for ref, items in threads.items()]


def sheet_comments(model: PackageModel, sheet_part: str) -> list[dict[str, Any]]:
    """The comments of one sheet: {r, c, author, text, threaded}."""
    found: dict[tuple[int, int], dict[str, Any]] = {}

    def add(ref: str, author: str, text: str, threaded: bool) -> None:
        try:
            r, c = parse_ref(ref)
        except (ValueError, OverflowError):
            return
        if len(found) < _MAX_COMMENTS:
            found[(r, c)] = {"r": r, "c": c, "author": author[:200], "text": text[:_MAX_TEXT], "threaded": threaded}

    for part in _targets(model, sheet_part, "comments"):
        for ref, who, text in _legacy(model, part):
            add(ref, who, text, False)
    persons = _persons(model)
    for part in _targets(model, sheet_part, "threadedComment"):
        for ref, who, text in _threaded(model, part, persons):
            add(ref, who, text, True)  # replaces the "[Threaded comment]" placeholder that the old part holds
    return sorted(found.values(), key=lambda x: (x["r"], x["c"]))


def external_links(model: PackageModel) -> list[str]:
    """The files the workbook links to (never opened)."""
    book = model.actual_name("xl/workbook.xml")
    if book is None:
        return []
    out: list[str] = []
    for part in _targets(model, book, "externalLink"):
        for rel in model.relationships(part):
            if rel.external and rel.target and rel.target not in out:
                out.append(rel.target[:500])
    return out
