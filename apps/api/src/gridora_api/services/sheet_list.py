"""The sheet list kept in the workbook metadata: names, order and visibility follow sheet
changes (and their undo).

`file_sheets` is the order of public sheet ids in the STORED file: a working copy that is
rebuilt imports that
file and pairs its sheets with these ids by position, then replays the history since the last save.
"""

from __future__ import annotations

from typing import Any

from gridora_contracts.models import SheetMeta, SheetStructureDelta

from ..db.models import WorkbookRow


def sheets_of(row: WorkbookRow) -> list[SheetMeta]:
    return [SheetMeta.model_validate(s) for s in row.meta_json.get("sheets", [])]


def file_sheet_ids(row: WorkbookRow) -> list[str]:
    ids = row.meta_json.get("file_sheets")
    return list(ids) if ids else [s["id"] for s in row.meta_json.get("sheets", [])]


def mark_saved(row: WorkbookRow) -> None:
    """The stored file now has the sheets as listed."""
    meta: dict[str, Any] = dict(row.meta_json)
    meta["file_sheets"] = [s["id"] for s in meta.get("sheets", [])]
    row.meta_json = meta


def _reindex(sheets: list[dict[str, Any]]) -> None:
    for i, s in enumerate(sheets):
        s["index"] = i


# what lies beside a sheet and goes with its copy, as in Excel
_COPIED = ("text_boxes", "sparklines", "shapes", "price_links", "pivots")


def _copy_objects(meta: dict[str, Any], source: str, new: str, *, undo: bool) -> None:
    for key in _COPIED:
        items = meta.get(key, [])
        rest = [x for x in items if x.get("sheet_id") != new]
        if not undo:
            rest += [{**x, "sheet_id": new} for x in items if x.get("sheet_id") == source]
        if rest != items:
            meta[key] = rest


def follow(row: WorkbookRow, delta: SheetStructureDelta, *, undo: bool) -> None:
    """Apply one sheet change (or take it back) to the metadata."""
    ch = delta.change
    op, sid = ch.get("op"), delta.sheet_id
    meta: dict[str, Any] = dict(row.meta_json)
    if "file_sheets" not in meta:  # the first sheet change: remember the stored file's order
        meta["file_sheets"] = [s["id"] for s in meta.get("sheets", [])]
    sheets = [dict(s) for s in meta.get("sheets", [])]
    here = next((i for i, s in enumerate(sheets) if s["id"] == sid), None)
    if op == "rename" and here is not None:
        sheets[here]["name"] = ch["old" if undo else "new"]
    elif op == "visible" and here is not None:
        sheets[here]["visible"] = ch["before" if undo else "after"]
    elif op == "move" and here is not None:
        item = sheets.pop(here)
        sheets.insert(int(ch["from" if undo else "to"]), item)
    elif op == "add":
        if undo and here is not None:
            sheets.pop(here)
        elif not undo:
            sheets.insert(int(ch["index"]), {
                "id": sid, "name": ch["name"], "index": int(ch["index"]), "visible": "visible",
                "row_count": 0, "col_count": 0, "frozen": None, "rtl": True,
            })
    elif op == "copy":
        _copy_objects(meta, str(ch.get("source")), str(sid), undo=undo)
        if undo and here is not None:
            sheets.pop(here)
        elif not undo:
            src = next((x for x in sheets if x["id"] == ch.get("source")), {})
            sheets.insert(int(ch["index"]), {
                "id": sid, "name": ch["name"], "index": int(ch["index"]), "visible": "visible",
                "row_count": src.get("row_count", 0), "col_count": src.get("col_count", 0),
                "frozen": src.get("frozen"), "rtl": bool(src.get("rtl")),
            })
    elif op == "delete":
        if not undo and here is not None:
            sheets.pop(here)
        elif undo:
            cells = ch.get("cells", [])
            sheets.insert(int(ch["index"]), {
                "id": sid, "name": ch["name"], "index": int(ch["index"]),
                "visible": ch.get("visible", "visible"),
                "row_count": max((int(c["r"]) + 1 for c in cells), default=0),
                "col_count": max((int(c["c"]) + 1 for c in cells), default=0),
                "frozen": ch.get("frozen"), "rtl": bool(ch.get("rtl")),
            })
    _reindex(sheets)
    meta["sheets"] = sheets
    row.meta_json = meta  # reassign: SQLAlchemy does not see in-place JSON mutation
