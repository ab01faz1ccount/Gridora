"""One isolation case per /api/v1 route that takes an id. Each is run as ANOTHER user against
the owner's resource and must answer 404 (never 403/200) without changing anything."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

Case = Callable[[Any, dict[str, str]], Any]

CSV = {"file": ("x.csv", b"a,b\n1,2\n", "text/csv")}


def _TABLE_SORT(ids: dict[str, str]) -> dict[str, object]:  # noqa: N802
    return {
        "type": "sort",
        "target": {"kind": "data_table", "table_id": ids["table"]},
        "params": {"keys": [{"column": "a"}]},
    }


TOOL: dict[str, object] = {
    "name": "sort by a column",
    "pipeline": {
        "name": "p",
        "input_kind": "sheet_range",
        "steps": [
            {
                "type": "sort",
                "params": {"keys": [{"column": {"$input": "col"}, "direction": "asc"}]},
            }
        ],
    },
    "inputs": [{"name": "col", "kind": "column", "label": "column"}],
}


def _CHART(ids: dict[str, str]) -> dict[str, object]:  # noqa: N802
    return {
        "document_id": ids["wb"],
        "type": "bar",
        "source": {
            "kind": "sheet_range",
            "range": {"sheet_id": ids["sheet"], "r0": 0, "c0": 0, "r1": 2, "c1": 2},
        },
        "series": [{"value_col": "تعداد", "category_col": "شهر"}],
    }


ISOLATION_CASES: dict[tuple[str, str], Case] = {
    ("GET", "/api/v1/workspaces/{id}"): lambda c, ids: c.get(f"/api/v1/workspaces/{ids['ws']}"),
    ("PATCH", "/api/v1/workspaces/{id}"): lambda c, ids: c.patch(
        f"/api/v1/workspaces/{ids['ws']}", json={"name": "hijacked"}
    ),
    ("DELETE", "/api/v1/workspaces/{id}"): lambda c, ids: c.delete(
        f"/api/v1/workspaces/{ids['ws']}?confirm=true"
    ),
    ("GET", "/api/v1/workspaces/{id}/files"): lambda c, ids: c.get(
        f"/api/v1/workspaces/{ids['ws']}/files"
    ),
    ("POST", "/api/v1/workspaces/{id}/files"): lambda c, ids: c.post(
        f"/api/v1/workspaces/{ids['ws']}/files", files=CSV
    ),
    ("POST", "/api/v1/workspaces/{id}/files/new"): lambda c, ids: c.post(
        f"/api/v1/workspaces/{ids['ws']}/files/new", json={"name": "x"}
    ),
    ("GET", "/api/v1/files/{id}/download"): lambda c, ids: c.get(
        f"/api/v1/files/{ids['file']}/download"
    ),
    ("GET", "/api/v1/jobs/{id}"): lambda c, ids: c.get(f"/api/v1/jobs/{ids['job']}"),
    ("PATCH", "/api/v1/files/{id}"): lambda c, ids: c.patch(
        f"/api/v1/files/{ids['file']}", json={"name": "x"}
    ),
    ("POST", "/api/v1/files/{id}/open"): lambda c, ids: c.post(f"/api/v1/files/{ids['file']}/open"),
    ("DELETE", "/api/v1/files/{id}"): lambda c, ids: c.delete(
        f"/api/v1/files/{ids['file']}?confirm=true"
    ),
    ("GET", "/api/v1/workbooks/{id}"): lambda c, ids: c.get(f"/api/v1/workbooks/{ids['wb']}"),
    ("GET", "/api/v1/workbooks/{id}/compatibility"): lambda c, ids: c.get(
        f"/api/v1/workbooks/{ids['wb']}/compatibility"
    ),
    ("GET", "/api/v1/workbooks/{id}/sheets/{sheet_id}/cells"): lambda c, ids: c.get(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/cells?r0=0&c0=0&rows=5&cols=5"
    ),
    ("PATCH", "/api/v1/workbooks/{id}/sheets/{sheet_id}/cells"): lambda c, ids: c.patch(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/cells",
        json={"base_seq": 0, "edits": [{"r": 0, "c": 0, "value": {"k": "num", "n": 1}}]},
    ),
    ("GET", "/api/v1/workbooks/{id}/sheets/{sheet_id}/date-columns"): lambda c, ids: c.get(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/date-columns"
    ),
    ("GET", "/api/v1/workbooks/{id}/sheets/{sheet_id}/find"): lambda c, ids: c.get(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/find?q=a"
    ),
    ("POST", "/api/v1/workbooks/{id}/sheets/{sheet_id}/fill"): lambda c, ids: c.post(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/fill",
        json={
            "base_seq": 0,
            "source": {"sheet_id": ids["sheet"], "r0": 0, "c0": 0, "r1": 0, "c1": 0},
            "target": {"sheet_id": ids["sheet"], "r0": 1, "c0": 0, "r1": 2, "c1": 0},
        },
    ),
    ("POST", "/api/v1/workbooks/{id}/sheets/{sheet_id}/structure"): lambda c, ids: c.post(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/structure",
        json={"base_seq": 0, "axis": "row", "op": "insert", "at": 0, "count": 1},
    ),
    ("POST", "/api/v1/workbooks/{id}/sheet-ops"): lambda c, ids: c.post(
        f"/api/v1/workbooks/{ids['wb']}/sheet-ops",
        json={"base_seq": 0, "op": "add", "name": "Other"},
    ),
    ("GET", "/api/v1/workbooks/{id}/styles"): lambda c, ids: c.get(
        f"/api/v1/workbooks/{ids['wb']}/styles?ids=0"
    ),
    ("POST", "/api/v1/workbooks/{id}/sheets/{sheet_id}/format"): lambda c, ids: c.post(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/format",
        json={
            "base_seq": 0,
            "range": {"sheet_id": ids["sheet"], "r0": 0, "c0": 0, "r1": 0, "c1": 0},
            "change": {"bold": True},
        },
    ),
    ("PUT", "/api/v1/workbooks/{id}/sheets/{sheet_id}/frozen"): lambda c, ids: c.put(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/frozen", json={"rows": 1, "cols": 0}
    ),
    ("GET", "/api/v1/workbooks/{id}/sheets/{sheet_id}/filter"): lambda c, ids: c.get(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/filter"
    ),
    ("PUT", "/api/v1/workbooks/{id}/sheets/{sheet_id}/filter"): lambda c, ids: c.put(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/filter", json={"filter": None}
    ),
    ("GET", "/api/v1/workbooks/{id}/sheets/{sheet_id}/filter/values"): lambda c, ids: c.get(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/filter/values?col=0"
    ),
    ("GET", "/api/v1/workbooks/{id}/sheets/{sheet_id}/current-region"): lambda c, ids: c.get(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/current-region?r=0&c=0"
    ),
    ("PUT", "/api/v1/workbooks/{id}/calendar"): lambda c, ids: c.put(
        f"/api/v1/workbooks/{ids['wb']}/calendar", json={"calendar": "hijri"}
    ),
    ("POST", "/api/v1/workbooks/{id}/save"): lambda c, ids: c.post(
        f"/api/v1/workbooks/{ids['wb']}/save"
    ),
    ("POST", "/api/v1/workbooks/{id}/export"): lambda c, ids: c.post(
        f"/api/v1/workbooks/{ids['wb']}/export", json={"format": "xlsx"}
    ),
    ("GET", "/api/v1/jobs/{id}/compatibility"): lambda c, ids: c.get(
        f"/api/v1/jobs/{ids['job']}/compatibility"
    ),
    ("GET", "/api/v1/workspaces/{id}/tables"): lambda c, ids: c.get(
        f"/api/v1/workspaces/{ids['ws']}/tables"
    ),
    ("POST", "/api/v1/workspaces/{id}/tables"): lambda c, ids: c.post(
        f"/api/v1/workspaces/{ids['ws']}/tables",
        json={"name": "t", "columns": [{"name": "a", "dtype": "int64"}], "rows": [[1]]},
    ),
    ("POST", "/api/v1/tables/from-range"): lambda c, ids: c.post(
        "/api/v1/tables/from-range",
        json={
            "workbook_id": ids["wb"],
            "range": {"sheet_id": ids["sheet"], "r0": 0, "c0": 0, "r1": 1, "c1": 1},
        },
    ),
    ("GET", "/api/v1/tables/{id}"): lambda c, ids: c.get(f"/api/v1/tables/{ids['table']}"),
    ("GET", "/api/v1/tables/{id}/rows"): lambda c, ids: c.get(
        f"/api/v1/tables/{ids['table']}/rows"
    ),
    ("POST", "/api/v1/tables/{id}/to-sheet"): lambda c, ids: c.post(
        f"/api/v1/tables/{ids['table']}/to-sheet",
        json={"workbook_id": ids["wb"], "sheet_id": ids["sheet"]},
    ),
    ("GET", "/api/v1/documents/{id}/charts"): lambda c, ids: c.get(
        f"/api/v1/documents/{ids['wb']}/charts"
    ),
    ("POST", "/api/v1/documents/{id}/charts"): lambda c, ids: c.post(
        f"/api/v1/documents/{ids['wb']}/charts", json=_CHART(ids)
    ),
    ("POST", "/api/v1/documents/{id}/charts/preview"): lambda c, ids: c.post(
        f"/api/v1/documents/{ids['wb']}/charts/preview", json=_CHART(ids)
    ),
    ("POST", "/api/v1/documents/{id}/charts/profile"): lambda c, ids: c.post(
        f"/api/v1/documents/{ids['wb']}/charts/profile", json={"source": _CHART(ids)["source"]}
    ),
    ("GET", "/api/v1/documents/{id}/versions"): lambda c, ids: c.get(
        f"/api/v1/documents/{ids['wb']}/versions"
    ),
    ("POST", "/api/v1/documents/{id}/versions"): lambda c, ids: c.post(
        f"/api/v1/documents/{ids['wb']}/versions", json={"name": "x"}
    ),
    ("DELETE", "/api/v1/documents/{id}/versions/{version_id}"): lambda c, ids: c.delete(
        f"/api/v1/documents/{ids['wb']}/versions/00000000-0000-0000-0000-000000000000"
    ),
    ("POST", "/api/v1/documents/{id}/versions/{version_id}/restore"): lambda c, ids: c.post(
        f"/api/v1/documents/{ids['wb']}/versions/00000000-0000-0000-0000-000000000000/restore",
        json={"base_seq": 0},
    ),
    ("GET", "/api/v1/workbooks/{id}/sheets/{sheet_id}/cells/{r}/{c}/history"): lambda c, ids: c.get(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/cells/0/0/history"
    ),
    ("POST", "/api/v1/workbooks/{id}/sheets/{sheet_id}/merge"): lambda c, ids: c.post(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/merge",
        json={
            "base_seq": 0,
            "range": {"sheet_id": ids["sheet"], "r0": 0, "c0": 0, "r1": 1, "c1": 1},
        },
    ),
    ("POST", "/api/v1/workbooks/{id}/shares"): lambda c, ids: c.post(
        f"/api/v1/workbooks/{ids['wb']}/shares", json={}
    ),
    ("GET", "/api/v1/workbooks/{id}/shares"): lambda c, ids: c.get(
        f"/api/v1/workbooks/{ids['wb']}/shares"
    ),
    ("DELETE", "/api/v1/workbooks/{id}/shares/{share_id}"): lambda c, ids: c.delete(
        f"/api/v1/workbooks/{ids['wb']}/shares/00000000-0000-4000-8000-000000000000"
    ),
    ("GET", "/api/v1/workbooks/{id}/sheets/{sheet_id}/row-heights"): lambda c, ids: c.get(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/row-heights"
    ),
    ("PUT", "/api/v1/workbooks/{id}/sheets/{sheet_id}/row-heights"): lambda c, ids: c.put(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/row-heights",
        json={"base_seq": 0, "rows": [0], "height": 30},
    ),
    ("GET", "/api/v1/workbooks/{id}/sheets/{sheet_id}/conditional-formats"): lambda c, ids: c.get(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/conditional-formats"
    ),
    ("PUT", "/api/v1/workbooks/{id}/sheets/{sheet_id}/conditional-formats"): lambda c, ids: c.put(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/conditional-formats",
        json={
            "base_seq": 0,
            "range": {"sheet_id": ids["sheet"], "r0": 0, "c0": 0, "r1": 0, "c1": 0},
        },
    ),
    ("GET", "/api/v1/workbooks/{id}/sheets/{sheet_id}/conditional-look"): lambda c, ids: c.get(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/conditional-look",
        params={"r0": 0, "c0": 0, "rows": 5, "cols": 5},
    ),
    ("GET", "/api/v1/workbooks/{id}/sheets/{sheet_id}/validations"): lambda c, ids: c.get(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/validations"
    ),
    ("PUT", "/api/v1/workbooks/{id}/sheets/{sheet_id}/validations"): lambda c, ids: c.put(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/validations",
        json={
            "base_seq": 0,
            "range": {"sheet_id": ids["sheet"], "r0": 0, "c0": 0, "r1": 0, "c1": 0},
        },
    ),
    ("GET", "/api/v1/workbooks/{id}/sheets/{sheet_id}/price-links"): lambda c, ids: c.get(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/price-links"
    ),
    ("PUT", "/api/v1/workbooks/{id}/sheets/{sheet_id}/price-links"): lambda c, ids: c.put(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/price-links",
        json={"base_seq": 0, "r": 0, "c": 0, "url": "https://shop.example/a"},
    ),
    ("DELETE", "/api/v1/workbooks/{id}/sheets/{sheet_id}/price-links"): lambda c, ids: c.delete(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/price-links", params={"r": 0, "c": 0}
    ),
    ("POST", "/api/v1/workbooks/{id}/sheets/{sheet_id}/price-links/refresh"): lambda c, ids: c.post(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/price-links/refresh",
        json={"base_seq": 0},
    ),
    ("GET", "/api/v1/workbooks/{id}/sheets/{sheet_id}/text-boxes"): lambda c, ids: c.get(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/text-boxes"
    ),
    ("PUT", "/api/v1/workbooks/{id}/sheets/{sheet_id}/text-boxes"): lambda c, ids: c.put(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/text-boxes", json={"boxes": []}
    ),
    ("POST", "/api/v1/workbooks/{id}/goal-seek"): lambda c, ids: c.post(
        f"/api/v1/workbooks/{ids['wb']}/goal-seek",
        json={
            "sheet_id": ids["sheet"],
            "target": {"r": 0, "c": 1},
            "goal": 1,
            "changing": {"r": 0, "c": 0},
        },
    ),
    ("GET", "/api/v1/workbooks/{id}/sheets/{sheet_id}/sparklines"): lambda c, ids: c.get(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/sparklines"
    ),
    ("PUT", "/api/v1/workbooks/{id}/sheets/{sheet_id}/sparklines"): lambda c, ids: c.put(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/sparklines", json={"sparklines": []}
    ),
    ("POST", "/api/v1/workbooks/{id}/sheets/{sheet_id}/paste-format"): lambda c, ids: c.post(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/paste-format",
        json={
            "base_seq": 0,
            "source": {"sheet_id": ids["sheet"], "r0": 0, "c0": 0, "r1": 0, "c1": 0},
            "target": {"sheet_id": ids["sheet"], "r0": 1, "c0": 0, "r1": 1, "c1": 0},
        },
    ),
    ("GET", "/api/v1/workbooks/{id}/sheets/{sheet_id}/pivots"): lambda c, ids: c.get(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/pivots"
    ),
    ("PUT", "/api/v1/workbooks/{id}/sheets/{sheet_id}/pivots"): lambda c, ids: c.put(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/pivots", json={"pivots": []}
    ),
    ("POST", "/api/v1/workbooks/{id}/sheets/{sheet_id}/pivots/fields"): lambda c, ids: c.post(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/pivots/fields",
        json={"r0": 0, "c0": 0, "r1": 1, "c1": 1},
    ),
    ("POST", "/api/v1/workbooks/{id}/sheets/{sheet_id}/pivots/{pivot_id}/refresh"): (
        lambda c, ids: c.post(
            f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/pivots/p1/refresh",
            json={"base_seq": 0},
        )
    ),
    ("GET", "/api/v1/workbooks/{id}/sheets/{sheet_id}/shapes"): lambda c, ids: c.get(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/shapes"
    ),
    ("PUT", "/api/v1/workbooks/{id}/sheets/{sheet_id}/shapes"): lambda c, ids: c.put(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/shapes", json={"shapes": []}
    ),
    ("GET", "/api/v1/workbooks/{id}/sheets/{sheet_id}/audit"): lambda c, ids: c.get(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/audit"
    ),
    ("GET", "/api/v1/workbooks/{id}/sheets/{sheet_id}/merges"): lambda c, ids: c.get(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/merges"
    ),
    ("GET", "/api/v1/workbooks/{id}/file-extras"): lambda c, ids: c.get(
        f"/api/v1/workbooks/{ids['wb']}/file-extras"
    ),
    ("GET", "/api/v1/workbooks/{id}/sheets/{sheet_id}/objects"): lambda c, ids: c.get(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/objects"
    ),
    ("POST", "/api/v1/workbooks/{id}/sheets/{sheet_id}/unmerge"): lambda c, ids: c.post(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/unmerge", json={"base_seq": 0}
    ),
    ("GET", "/api/v1/workbooks/{id}/sheets/{sheet_id}/cells/{r}/{c}/explain"): lambda c, ids: c.get(
        f"/api/v1/workbooks/{ids['wb']}/sheets/{ids['sheet']}/cells/0/0/explain"
    ),
    ("POST", "/api/v1/documents/{id}/suggestions"): lambda c, ids: c.post(
        f"/api/v1/documents/{ids['wb']}/suggestions", json={"source": _CHART(ids)["source"]}
    ),
    ("PUT", "/api/v1/charts/{id}"): lambda c, ids: c.put(
        f"/api/v1/charts/{ids['chart']}", json=_CHART(ids)
    ),
    ("DELETE", "/api/v1/charts/{id}"): lambda c, ids: c.delete(f"/api/v1/charts/{ids['chart']}"),
    ("GET", "/api/v1/charts/{id}/data"): lambda c, ids: c.get(
        f"/api/v1/charts/{ids['chart']}/data"
    ),
    ("GET", "/api/v1/tools/{id}"): lambda c, ids: c.get(f"/api/v1/tools/{ids['tool']}"),
    ("PUT", "/api/v1/tools/{id}"): lambda c, ids: c.put(f"/api/v1/tools/{ids['tool']}", json=TOOL),
    ("GET", "/api/v1/tools/{id}/versions"): lambda c, ids: c.get(
        f"/api/v1/tools/{ids['tool']}/versions"
    ),
    ("GET", "/api/v1/tools/{id}/versions/{version}"): lambda c, ids: c.get(
        f"/api/v1/tools/{ids['tool']}/versions/1"
    ),
    ("DELETE", "/api/v1/tools/{id}"): lambda c, ids: c.delete(f"/api/v1/tools/{ids['tool']}"),
    ("POST", "/api/v1/tools/{id}/run"): lambda c, ids: c.post(
        f"/api/v1/tools/{ids['tool']}/run",
        json={
            "workbook_id": ids["wb"],
            "base_seq": 0,
            "target": {
                "kind": "sheet_range",
                "range": {"sheet_id": ids["sheet"], "r0": 0, "c0": 0, "r1": 1, "c1": 1},
            },
        },
    ),
    ("POST", "/api/v1/tables/{table_id}/tools/{id}/run"): lambda c, ids: c.post(
        f"/api/v1/tables/{ids['table']}/tools/{ids['tool']}/run",
        json={"inputs": {}, "base_seq": 0},
    ),
    ("DELETE", "/api/v1/tables/{id}"): lambda c, ids: c.delete(
        f"/api/v1/tables/{ids['table']}?confirm=true"
    ),
    ("POST", "/api/v1/tables/{id}/operations/preview"): lambda c, ids: c.post(
        f"/api/v1/tables/{ids['table']}/operations/preview", json=_TABLE_SORT(ids)
    ),
    ("POST", "/api/v1/tables/{id}/operations"): lambda c, ids: c.post(
        f"/api/v1/tables/{ids['table']}/operations",
        json={"operation": _TABLE_SORT(ids), "base_seq": 0},
    ),
    ("POST", "/api/v1/tables/{id}/undo"): lambda c, ids: c.post(
        f"/api/v1/tables/{ids['table']}/undo"
    ),
    ("POST", "/api/v1/tables/{id}/redo"): lambda c, ids: c.post(
        f"/api/v1/tables/{ids['table']}/redo"
    ),
    ("GET", "/api/v1/tables/{id}/history"): lambda c, ids: c.get(
        f"/api/v1/tables/{ids['table']}/history"
    ),
    ("POST", "/api/v1/tables/{id}/export"): lambda c, ids: c.post(
        f"/api/v1/tables/{ids['table']}/export", json={"format": "csv"}
    ),
    ("GET", "/api/v1/documents/{id}/history"): lambda c, ids: c.get(
        f"/api/v1/documents/{ids['wb']}/history"
    ),
    ("POST", "/api/v1/documents/{id}/undo"): lambda c, ids: c.post(
        f"/api/v1/documents/{ids['wb']}/undo"
    ),
    ("POST", "/api/v1/documents/{id}/redo"): lambda c, ids: c.post(
        f"/api/v1/documents/{ids['wb']}/redo"
    ),
    ("POST", "/api/v1/documents/{id}/operations/preview"): lambda c, ids: c.post(
        f"/api/v1/documents/{ids['wb']}/operations/preview",
        json={
            "type": "sort",
            "params": {"columns": [{"column": 0}]},
            "target": {
                "kind": "sheet_range",
                "range": {"sheet_id": ids["sheet"], "r0": 0, "c0": 0, "r1": 1, "c1": 1},
            },
        },
    ),
    ("POST", "/api/v1/documents/{id}/operations"): lambda c, ids: c.post(
        f"/api/v1/documents/{ids['wb']}/operations",
        json={
            "base_seq": 0,
            "operation": {
                "type": "sort",
                "params": {"columns": [{"column": 0}]},
                "target": {
                    "kind": "sheet_range",
                    "range": {"sheet_id": ids["sheet"], "r0": 0, "c0": 0, "r1": 1, "c1": 1},
                },
            },
        },
    ),
}


# Routes that need no sign-in on purpose: the secret in the path is the credential. They are
# checked in test_shares_api.py (wrong, revoked and expired secrets are 404; nothing is changed).
PUBLIC_ROUTES = {
    ("GET", "/api/v1/shared/{token}"),
    ("GET", "/api/v1/shared/{token}/sheets/{sheet_id}/cells"),
}
