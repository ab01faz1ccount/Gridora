"""Data Tables end to end on the REAL engine and the REAL dataops package (Parquet on disk)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from gridora_contracts.models import DataTable, TablePreview, TableRows

from gridora_api.main import create_app

from .conftest import PASSWORD, ScanningClient, Session, fast_settings, forbidden_fragments
from .e2e_kit import Doc, set_cell
from .helpers import wait_job

pytest.importorskip("gridora_engine", reason="packages/engine is not installed")
pytest.importorskip("gridora_dataops", reason="packages/dataops is not installed")
pytest.importorskip("polars", reason="polars is not installed")

COLS = [{"name": "name", "dtype": "string"}, {"name": "qty", "dtype": "int64"}]
ROWS = [["علی", 3], ["رضا", 1], ["ب", 2]]


@pytest.fixture
def tuser(tmp_path: Path, make_user: Any) -> Iterator[Session]:
    app = create_app(fast_settings(tmp_path / "t", engine="real", dataops="real"))
    make_user("tara")
    c = ScanningClient(app, base_url="https://testserver", raise_server_exceptions=False)
    c.forbidden = forbidden_fragments(fast_settings(tmp_path / "t"))
    c.__enter__()
    r = c.post("/api/v1/auth/login", json={"username": "tara", "password": PASSWORD})
    yield Session(c, "tara", r.json()["data"]["csrf_token"])
    c.__exit__(None, None, None)


def _ws(s: Session) -> str:
    return str(s.post("/api/v1/workspaces", json={"name": "w"}).json()["data"]["id"])


def _make(s: Session, ws: str) -> DataTable:
    r = s.post(f"/api/v1/workspaces/{ws}/tables", json={"name": "T", "columns": COLS, "rows": ROWS})
    assert r.status_code == 201, r.text
    return DataTable.model_validate(r.json()["data"])


def test_create_get_list_and_page_rows(tuser: Session) -> None:
    ws = _ws(tuser)
    t = _make(tuser, ws)
    assert t.row_count == 3 and t.version == 1 and t.workspace_id == ws
    assert [c.name for c in t.columns] == ["name", "qty"]
    got = tuser.get(f"/api/v1/tables/{t.id}")
    assert got.status_code == 200 and DataTable.model_validate(got.json()["data"]).id == t.id
    listed = tuser.get(f"/api/v1/workspaces/{ws}/tables").json()["data"]
    assert [x["id"] for x in listed] == [t.id]

    page = TableRows.model_validate(tuser.get(f"/api/v1/tables/{t.id}/rows?limit=2").json()["data"])
    assert page.rows == [["علی", 3], ["رضا", 1]] and page.row_count == 3 and page.offset == 0
    desc = tuser.get(f"/api/v1/tables/{t.id}/rows?sort=-qty").json()["data"]["rows"]
    assert [r[1] for r in desc] == [3, 2, 1]
    assert tuser.get(f"/api/v1/tables/{t.id}/rows?sort=nope").status_code == 400


def test_bad_create_requests_are_typed_errors(tuser: Session) -> None:
    ws = _ws(tuser)
    bad = {"name": "T", "columns": COLS, "rows": [["x", "not a number"]]}
    r = tuser.post(f"/api/v1/workspaces/{ws}/tables", json=bad)
    assert r.status_code == 400 and r.json()["error"]["code"] == "validation_failed"
    assert tuser.get(f"/api/v1/workspaces/{ws}/tables").json()["data"] == []  # nothing registered
    for body in ({"name": "", "columns": COLS}, {"name": "T", "columns": []}):
        assert tuser.post(f"/api/v1/workspaces/{ws}/tables", json=body).status_code == 400
    assert tuser.get("/api/v1/tables/not-a-uuid").status_code == 404


def test_table_from_a_sheet_range_preview_then_create(tuser: Session) -> None:
    d = Doc(tuser, "real")
    rng = {"sheet_id": d.sheet, "r0": 0, "c0": 0, "r1": 2, "c1": 2}
    body: dict[str, Any] = {"workbook_id": d.wb, "range": rng, "header_row": True}
    pv = tuser.post("/api/v1/tables/from-range", json={**body, "preview": True})
    assert pv.status_code == 200, pv.text
    prev = TablePreview.model_validate(pv.json()["data"])
    assert [c.name for c in prev.columns] == ["نام", "تعداد", "شهر"] and prev.row_count == 2

    ws = tuser.get("/api/v1/workspaces").json()["data"][0]["id"]  # Doc made the only workspace
    stored = tuser.get(f"/api/v1/workspaces/{ws}/tables").json()["data"]
    assert stored == []  # the preview stored nothing
    r = tuser.post("/api/v1/tables/from-range", json={**body, "name": "From sheet"})
    assert r.status_code == 200, r.text
    t = DataTable.model_validate(r.json()["data"])
    assert t.name == "From sheet" and t.row_count == 2
    assert t.source is not None and t.source.workbook_id == d.wb and t.source.link == "snapshot"
    rows = tuser.get(f"/api/v1/tables/{t.id}/rows").json()["data"]["rows"]
    assert rows[0][0] == "علی" and rows[1][2] == "شیراز"


def test_deleting_the_workspace_removes_its_tables(tuser: Session) -> None:
    ws = _ws(tuser)
    t = _make(tuser, ws)
    assert tuser.delete(f"/api/v1/workspaces/{ws}?confirm=true").status_code == 204
    assert tuser.get(f"/api/v1/tables/{t.id}").status_code == 404


def test_table_to_sheet_is_undoable_and_never_overwrites(tuser: Session) -> None:
    d = Doc(tuser, "real")
    ws = tuser.get("/api/v1/workspaces").json()["data"][0]["id"]
    t = _make(tuser, ws)
    before = d.cells()
    body = {"workbook_id": d.wb, "sheet_id": d.sheet, "row": 0, "col": 5}
    r = tuser.post(f"/api/v1/tables/{t.id}/to-sheet", json=body)
    assert r.status_code == 200, r.text
    res = r.json()["data"]
    assert res["history_entry"]["seq"] == 1 and len(res["cells"]) == 8  # header + 3 rows x 2
    cells = d.cells()
    assert cells[(0, 5)]["s"] == "name" and cells[(1, 6)]["n"] == 3

    again = tuser.post(f"/api/v1/tables/{t.id}/to-sheet", json=body)  # the area is now occupied
    assert again.status_code == 409, again.text
    assert again.json()["error"]["details"][0]["code"] == "would_overwrite"
    stale = tuser.post(f"/api/v1/tables/{t.id}/to-sheet", json={**body, "col": 9, "base_seq": 0})
    assert stale.status_code == 409  # the client has not seen the entry just made

    assert d.undo().status_code == 200
    assert d.cells() == before
    assert d.redo().status_code == 200
    assert d.cells() == cells


# ------------------------------------------------------------------------------------ charts
def _sheet_chart(d: Doc) -> dict[str, Any]:
    return {
        "document_id": d.wb,
        "type": "bar",
        "title": "تعداد به تفکیک شهر",
        "source": {
            "kind": "sheet_range",
            "range": {"sheet_id": d.sheet, "r0": 0, "c0": 0, "r1": 2, "c1": 2},
        },
        "series": [{"value_col": "تعداد", "category_col": "شهر"}],
    }


def test_a_chart_keeps_its_place_on_the_sheet(tuser: Session) -> None:
    d = Doc(tuser, "real")
    spot = {"sheet_id": d.sheet, "r": 4, "c": 5, "dx": 6, "dy": 7, "w": 400, "h": 250}
    r = tuser.post(f"/api/v1/documents/{d.wb}/charts", json={**_sheet_chart(d), "placement": spot})
    assert r.status_code == 201, r.text
    cid = r.json()["data"]["id"]
    listed = tuser.get(f"/api/v1/documents/{d.wb}/charts").json()["data"]
    assert listed[0]["placement"] == spot
    moved = {**_sheet_chart(d), "placement": {**spot, "r": 9}}
    assert tuser.put(f"/api/v1/charts/{cid}", json=moved).json()["data"]["placement"]["r"] == 9
    plain = tuser.put(f"/api/v1/charts/{cid}", json=_sheet_chart(d))
    assert plain.json()["data"]["placement"] is None
    from_file = {**_sheet_chart(d), "origin": "xl/charts/chart1.xml"}
    made = tuser.put(f"/api/v1/charts/{cid}", json=from_file)
    assert made.json()["data"]["origin"] == "xl/charts/chart1.xml"
    tiny = {**_sheet_chart(d), "placement": {**spot, "w": 5}}
    assert tuser.put(f"/api/v1/charts/{cid}", json=tiny).status_code in (400, 422)


def test_chart_crud_and_data_from_a_sheet_range(tuser: Session) -> None:
    d = Doc(tuser, "real")
    r = tuser.post(f"/api/v1/documents/{d.wb}/charts", json=_sheet_chart(d))
    assert r.status_code == 201, r.text
    chart = r.json()["data"]
    assert chart["id"] and chart["document_id"] == d.wb

    assert [c["id"] for c in tuser.get(f"/api/v1/documents/{d.wb}/charts").json()["data"]] == [
        chart["id"]
    ]
    data = tuser.get(f"/api/v1/charts/{chart['id']}/data")
    assert data.status_code == 200, data.text
    body = data.json()["data"]
    assert body["categories"] == ["تهران", "شیراز"]
    assert body["series"][0]["values"] == [3, 4.5]

    changed = {**_sheet_chart(d), "type": "line", "title": "x"}
    put = tuser.put(f"/api/v1/charts/{chart['id']}", json=changed)
    assert put.status_code == 200 and put.json()["data"]["type"] == "line"
    assert tuser.delete(f"/api/v1/charts/{chart['id']}").status_code == 204
    assert tuser.get(f"/api/v1/documents/{d.wb}/charts").json()["data"] == []
    assert tuser.get(f"/api/v1/charts/{chart['id']}/data").status_code == 404


def test_chart_with_an_unknown_column_is_a_typed_error(tuser: Session) -> None:
    d = Doc(tuser, "real")
    spec = _sheet_chart(d)
    spec["series"] = [{"value_col": "nope", "category_col": "شهر"}]
    cid = tuser.post(f"/api/v1/documents/{d.wb}/charts", json=spec).json()["data"]["id"]
    r = tuser.get(f"/api/v1/charts/{cid}/data")
    assert r.status_code == 400 and r.json()["error"]["code"] == "validation_failed", r.text


def test_a_chart_source_must_live_in_its_own_document(tuser: Session) -> None:
    a, b = Doc(tuser, "real"), Doc(tuser, "real")
    other = _sheet_chart(b)  # b's sheet, offered to a's document
    r = tuser.post(f"/api/v1/documents/{a.wb}/charts", json=other)
    assert r.status_code == 400, r.text
    assert r.json()["error"]["details"][0]["code"] == "chart.bad_source"
    ws = tuser.get("/api/v1/workspaces").json()["data"][0]["id"]
    t = _make(tuser, ws)
    as_table = {**_sheet_chart(a), "source": {"kind": "data_table", "table_id": t.id}}
    assert tuser.post(f"/api/v1/documents/{a.wb}/charts", json=as_table).status_code == 400


def test_chart_over_a_data_table(tuser: Session) -> None:
    ws = _ws(tuser)
    t = _make(tuser, ws)
    spec = {
        "document_id": t.id,
        "type": "bar",
        "source": {"kind": "data_table", "table_id": t.id},
        "series": [{"value_col": "qty", "category_col": "name"}],
    }
    r = tuser.post(f"/api/v1/documents/{t.id}/charts", json=spec)
    assert r.status_code == 201, r.text
    data = tuser.get(f"/api/v1/charts/{r.json()['data']['id']}/data")
    assert data.status_code == 200, data.text
    assert data.json()["data"]["series"][0]["values"] == [3, 1, 2]


_EVERY_TYPE = {
    "bar": ({"value_col": 1, "category_col": 0, "aggregate": "sum"}, None, None),
    "line": ({"value_col": 1, "category_col": 0, "aggregate": "sum"}, None, None),
    "area": ({"value_col": 1, "category_col": 0, "aggregate": "sum"}, None, None),
    "pie": ({"value_col": 1, "category_col": 0, "aggregate": "sum"}, None, None),
    "scatter": ({"value_col": 1, "category_col": 1}, None, None),
    "histogram": ({"value_col": 1}, None, "histogram"),
    "boxplot": ({"value_col": 1, "category_col": 2}, None, "boxplot"),
    "heatmap": ({"value_col": 1, "category_col": 0, "aggregate": "sum"}, 2, "heatmap"),
    "treemap": ({"value_col": 1, "category_col": 0, "aggregate": "sum"}, None, "treemap"),
    "waterfall": ({"value_col": 1, "category_col": 0}, None, "waterfall"),
}


@pytest.mark.parametrize("kind", list(_EVERY_TYPE))
def test_every_chart_type_can_be_saved_listed_computed_edited_and_deleted(
    tuser: Session, kind: str
) -> None:
    d = Doc(tuser, "real")
    series, split, meta_kind = _EVERY_TYPE[kind]
    spec = {
        **_sheet_chart(d),
        "type": kind,
        "series": [series],
        **({"series_by": split} if split is not None else {}),
    }
    made = tuser.post(f"/api/v1/documents/{d.wb}/charts", json=spec)
    assert made.status_code == 201, made.text
    cid = made.json()["data"]["id"]
    assert [c["type"] for c in tuser.get(f"/api/v1/documents/{d.wb}/charts").json()["data"]] == [
        kind
    ]
    data = tuser.get(f"/api/v1/charts/{cid}/data")
    assert data.status_code == 200, data.text
    body = data.json()["data"]
    assert body["categories_kind"] is not None or kind == "scatter" or body["categories"] == []
    if meta_kind:
        assert body["meta"]["kind"] == meta_kind
    edited = tuser.put(f"/api/v1/charts/{cid}", json={**made.json()["data"], "title": "edited"})
    assert (
        edited.status_code == 200
        and edited.json()["data"]["title"] == "edited"
        and edited.json()["data"]["type"] == kind
    )
    assert tuser.delete(f"/api/v1/charts/{cid}").status_code in (200, 204)


def test_chart_preview_returns_data_and_stores_nothing(tuser: Session) -> None:
    d = Doc(tuser, "real")
    spec = {
        **_sheet_chart(d),
        "options": {"stacked": False, "legend": True, "labels": "value"},
        "sort": {"by": "value", "direction": "desc"},
    }
    r = tuser.post(f"/api/v1/documents/{d.wb}/charts/preview", json=spec)
    assert r.status_code == 200, r.text
    body = r.json()["data"]
    assert body["categories"] == ["شیراز", "تهران"] and body["series"][0]["values"] == [4.5, 3]
    assert body["categories_kind"] == "category" and body["notes"] == []
    assert tuser.get(f"/api/v1/documents/{d.wb}/charts").json()["data"] == []


def test_chart_preview_explains_what_is_wrong_and_where(tuser: Session) -> None:
    d = Doc(tuser, "real")
    spec = {
        **_sheet_chart(d),
        "series": [{"value_col": "شهر", "category_col": "شهر", "aggregate": "sum"}],
    }
    r = tuser.post(f"/api/v1/documents/{d.wb}/charts/preview", json=spec)
    assert r.status_code == 400 and r.json()["error"]["code"] == "validation_failed", r.text
    detail = r.json()["error"]["details"][0]
    assert detail["path"] == "/series/0/value_col" and "numeric" in detail["message"]
    other = {**_sheet_chart(Doc(tuser, "real"))}
    assert tuser.post(f"/api/v1/documents/{d.wb}/charts/preview", json=other).status_code == 400


def test_chart_preview_and_profile_are_the_owners_only(tuser: Session) -> None:
    d = Doc(tuser, "real")
    nope = "00000000-0000-0000-0000-000000000000"
    assert (
        tuser.post(f"/api/v1/documents/{nope}/charts/preview", json=_sheet_chart(d)).status_code
        == 404
    )
    assert (
        tuser.post(
            f"/api/v1/documents/{nope}/charts/profile", json={"source": _sheet_chart(d)["source"]}
        ).status_code
        == 404
    )


def test_chart_profile_of_a_sheet_range_suggests_a_chart(tuser: Session) -> None:
    d = Doc(tuser, "real")
    r = tuser.post(
        f"/api/v1/documents/{d.wb}/charts/profile", json={"source": _sheet_chart(d)["source"]}
    )
    assert r.status_code == 200, r.text
    prof = r.json()["data"]
    assert prof["rows"] == 2 and [c["name"] for c in prof["columns"]] == ["نام", "تعداد", "شهر"]
    assert [c["looks_like"] for c in prof["columns"]] == ["category", "measure", "category"]
    bar = prof["suggestions"][0]
    assert bar["type"] == "bar" and bar["reason"] == "category_and_number"
    assert (bar["series"][0]["category_col"], bar["series"][0]["value_col"]) == (0, 1)


def test_chart_profile_and_preview_over_a_data_table(tuser: Session) -> None:
    ws = _ws(tuser)
    t = _make(tuser, ws)
    src = {"kind": "data_table", "table_id": t.id}
    prof = tuser.post(f"/api/v1/documents/{t.id}/charts/profile", json={"source": src})
    assert prof.status_code == 200, prof.text
    cols = prof.json()["data"]["columns"]
    assert [c["name"] for c in cols] == ["name", "qty"] and cols[0]["looks_like"] == "category"
    assert (
        cols[1]["looks_like"] == "identifier"
    )  # 1, 2, 3 reads as a row counter; the person can still pick it
    spec = {
        "document_id": t.id,
        "type": "bar",
        "source": src,
        "series": [{"value_col": "qty", "category_col": "name", "aggregate": "sum"}],
    }
    out = tuser.post(f"/api/v1/documents/{t.id}/charts/preview", json=spec)
    assert out.status_code == 200, out.text
    assert out.json()["data"]["categories"] == ["علی", "رضا", "ب"]
    assert out.json()["data"]["series"][0]["values"] == [3, 1, 2]
    wrong = {"kind": "data_table", "table_id": "00000000-0000-0000-0000-000000000000"}
    assert (
        tuser.post(f"/api/v1/documents/{t.id}/charts/profile", json={"source": wrong}).status_code
        == 400
    )


# --------------------------------------------------------------------------------- suggestions
def test_suggestions_of_a_data_table_and_a_sheet_range(tuser: Session) -> None:
    ws = _ws(tuser)
    t = _make(tuser, ws)
    src = {"kind": "data_table", "table_id": t.id}
    r = tuser.post(f"/api/v1/documents/{t.id}/suggestions", json={"source": src, "limit": 5})
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["rows"] == 3 and isinstance(data["suggestions"], list)
    d = Doc(tuser, "real")
    r2 = tuser.post(
        f"/api/v1/documents/{d.wb}/suggestions", json={"source": _sheet_chart(d)["source"]}
    )
    assert r2.status_code == 200, r2.text
    for s in r2.json()["data"]["suggestions"]:
        assert (
            s["rule"] and s["operation"] and "params" in s
        )  # counts only: no cell values in evidence
        assert all(isinstance(v, int | float | str) for v in s["evidence"].values())


def test_suggestions_are_the_owners_only_and_validate_the_source(tuser: Session) -> None:
    ws = _ws(tuser)
    t = _make(tuser, ws)
    nope = "00000000-0000-0000-0000-000000000000"
    src = {"kind": "data_table", "table_id": t.id}
    assert (
        tuser.post(f"/api/v1/documents/{nope}/suggestions", json={"source": src}).status_code == 404
    )
    wrong = {"kind": "data_table", "table_id": nope}
    assert (
        tuser.post(f"/api/v1/documents/{t.id}/suggestions", json={"source": wrong}).status_code
        == 400
    )
    assert (
        tuser.post(
            f"/api/v1/documents/{t.id}/suggestions", json={"source": src, "limit": 99}
        ).status_code
        == 400
    )


# ------------------------------------------------------------------------------ data validation
def _rng(sheet: str, r0: int, c0: int, r1: int, c1: int) -> dict:
    return {"sheet_id": sheet, "r0": r0, "c0": c0, "r1": r1, "c1": c1}


def _list(sheet: str, r0: int, c0: int, r1: int, c1: int, items: list[str]) -> dict:
    return {
        "kind": "list",
        "items": items,
        "ranges": [_rng(sheet, r0, c0, r1, c1)],
        "allow_blank": True,
        "show_error": True,
    }


def test_make_a_drop_down_list_cut_it_back_and_undo(tuser: Session) -> None:
    d = Doc(tuser, "real")
    url = f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}/validations"
    assert tuser.get(url).json()["data"]["validations"] == []
    body = {
        "base_seq": 0,
        "range": _rng(d.sheet, 0, 6, 9, 6),
        "validation": _list(d.sheet, 0, 6, 9, 6, ["red", "green"]),
    }
    r = tuser.put(url, json=body)
    assert r.status_code == 200, r.text
    rules = tuser.get(url).json()["data"]["validations"]
    assert [(v["items"], v["ranges"][0]["r1"]) for v in rules] == [(["red", "green"], 9)]
    assert rules[0]["ranges"][0]["sheet_id"] == d.sheet
    # a second list inside the first takes those cells over; the rest of the first stays
    inner = {
        "base_seq": 1,
        "range": _rng(d.sheet, 3, 6, 4, 6),
        "validation": _list(d.sheet, 3, 6, 4, 6, ["x"]),
    }
    assert tuser.put(url, json=inner).status_code == 200
    got = tuser.get(url).json()["data"]["validations"]
    flat = sorted((v["items"][0], r["r0"], r["r1"]) for v in got for r in v["ranges"])
    assert flat == [("red", 0, 2), ("red", 5, 9), ("x", 3, 4)]
    # removing the rule on part of the range
    clear = {"base_seq": 2, "range": _rng(d.sheet, 0, 6, 9, 6), "validation": None}
    assert tuser.put(url, json=clear).status_code == 200
    assert tuser.get(url).json()["data"]["validations"] == []
    assert (
        d.undo().status_code == 200 and d.undo().status_code == 200 and d.undo().status_code == 200
    )
    assert tuser.get(url).json()["data"]["validations"] == []
    assert d.redo().status_code == 200
    assert len(tuser.get(url).json()["data"]["validations"]) == 1


def test_a_bad_list_is_refused_with_a_reason(tuser: Session) -> None:
    d = Doc(tuser, "real")
    url = f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}/validations"

    def put(items, seq=0):
        return tuser.put(
            url,
            json={
                "base_seq": seq,
                "range": _rng(d.sheet, 0, 6, 3, 6),
                "validation": _list(d.sheet, 0, 6, 3, 6, items),
            },
        )

    for bad in (["a,b"], ['say "x"'], [""], ["x"] * 201, ["y" * 300]):
        assert put(bad).status_code == 400, bad
    assert (
        tuser.put(
            url, json={"base_seq": 0, "range": _rng(d.sheet, 0, 6, 3, 6), "validation": None}
        ).status_code
        == 409
    )
    assert put(["a"]).status_code == 200
    assert put(["a"], 1).status_code == 409  # nothing would change
    assert tuser.get(f"/api/v1/workbooks/{d.wb}/sheets/nope/validations").status_code == 404


# ----------------------------------------------------------------------------------- formula audit
def test_audit_finds_a_typed_number_among_formulas(tuser: Session) -> None:
    d = Doc(tuser, "real")
    edits = []
    for r in range(8):
        edits += [set_cell(r, 7, {"k": "num", "n": r}), {"r": r, "c": 8, "formula": f"=H{r + 1}*2"}]
    assert d.edit(edits, 0).status_code == 200
    assert d.edit([set_cell(4, 8, {"k": "num", "n": 99})], 1).status_code == 200
    url = f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}/audit"
    data = tuser.get(url).json()["data"]
    found = [(i["kind"], i["r"], i["c"]) for i in data["issues"]]
    assert ("hardcoded_number", 4, 8) in found and data["sheet_id"] == d.sheet
    assert tuser.get(f"/api/v1/workbooks/{d.wb}/sheets/nope/audit").status_code == 404


# ------------------------------------------------------------------------------- named versions
NUM = lambda n: {"k": "num", "n": n}  # noqa: E731


def test_name_a_version_change_things_and_go_back_as_a_new_undoable_step(tuser: Session) -> None:
    d = Doc(tuser, "real")
    base = f"/api/v1/documents/{d.wb}/versions"
    assert d.edit([set_cell(0, 5, NUM(1))], 0).status_code == 200
    mark = tuser.post(base, json={"name": "before cleaning"}).json()["data"]
    assert mark["seq"] == 1 and mark["reachable"] is True and mark["name"] == "before cleaning"
    assert d.edit([set_cell(0, 5, NUM(2)), set_cell(1, 5, NUM(3))], 1).status_code == 200
    assert d.edit([set_cell(0, 5, NUM(9))], 2).status_code == 200
    stale = tuser.post(f"{base}/{mark['id']}/restore", json={"base_seq": 2})
    assert stale.status_code == 409
    r = tuser.post(f"{base}/{mark['id']}/restore", json={"base_seq": 3})
    assert r.status_code == 200, r.text
    cells = d.cells()
    assert cells[(0, 5)] == NUM(1) and cells.get((1, 5)) is None
    assert [e["label"] for e in d.history().json()["data"]][0] == "history.restore_version"
    assert d.undo().status_code == 200  # one step gives the later state back
    assert d.cells()[(0, 5)] == NUM(9)
    listed = tuser.get(base).json()["data"]
    assert [(m["name"], m["reachable"]) for m in listed] == [("before cleaning", True)]


def test_a_version_that_cannot_be_reached_says_why_and_a_name_can_be_forgotten(
    tuser: Session,
) -> None:
    d = Doc(tuser, "real")
    base = f"/api/v1/documents/{d.wb}/versions"
    assert d.edit([set_cell(0, 5, NUM(1))], 0).status_code == 200
    mark = tuser.post(base, json={"name": "a"}).json()["data"]
    same = tuser.post(f"{base}/{mark['id']}/restore", json={"base_seq": 1})
    assert same.status_code == 409 and "version.same" in same.text
    assert d.undo().status_code == 200
    newer = tuser.post(f"{base}/{mark['id']}/restore", json={"base_seq": 0})
    assert newer.status_code == 409 and "version.newer" in newer.text
    assert d.edit([set_cell(0, 5, NUM(7))], 0).status_code == 200  # the undone step is discarded
    assert tuser.get(base).json()["data"][0]["reachable"] is False
    gone = tuser.post(f"{base}/{mark['id']}/restore", json={"base_seq": 2})
    assert gone.status_code == 409 and "version.unreachable" in gone.text
    assert tuser.delete(f"{base}/{mark['id']}").status_code == 200
    assert tuser.get(base).json()["data"] == []
    assert tuser.delete(f"{base}/{mark['id']}").status_code == 404
    assert tuser.post(base, json={"name": ""}).status_code == 400


def test_the_change_log_of_one_cell(tuser: Session) -> None:
    d = Doc(tuser, "real")
    for seq, n in enumerate((1, 2, 3)):
        assert d.edit([set_cell(0, 5, NUM(n)), set_cell(5, 5, NUM(n))], seq).status_code == 200
    url = f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}/cells"
    log = tuser.get(f"{url}/0/5/history").json()["data"]
    assert [c["seq"] for c in log["changes"]] == [3, 2, 1] and log["truncated"] is False
    assert log["changes"][0]["before"]["v"] == NUM(2) and log["changes"][0]["after"]["v"] == NUM(3)
    assert tuser.get(f"{url}/9/9/history").json()["data"]["changes"] == []
    assert tuser.get(f"/api/v1/workbooks/{d.wb}/sheets/nope/cells/0/0/history").status_code == 404


# --------------------------------------------------------------------------------- merged cells
def _merged_xlsx() -> bytes:
    """A sheet whose A1:A2 ("North") and A3:A4 ("South") are merged, as raw XML (no library)."""
    import io
    import zipfile

    ns = (
        'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    )
    hdr = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    rows = (
        '<row r="1"><c r="A1" t="inlineStr"><is><t>North</t></is></c><c r="B1"><v>1</v></c></row>'
        '<row r="2"><c r="B2"><v>2</v></c></row>'
        '<row r="3"><c r="A3" t="inlineStr"><is><t>South</t></is></c><c r="B3"><v>3</v></c></row>'
        '<row r="4"><c r="B4"><v>4</v></c></row>'
    )
    sheet = (
        f'{hdr}<worksheet {ns}><dimension ref="A1:B4"/><sheetData>{rows}</sheetData>'
        '<mergeCells count="2"><mergeCell ref="A1:A2"/><mergeCell ref="A3:A4"/>'
        "</mergeCells></worksheet>"
    )
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pkg = "http://schemas.openxmlformats.org/package/2006/relationships"
    ct_main = "application/vnd.openxmlformats-officedocument.spreadsheetml"
    parts = {
        "[Content_Types].xml": (
            f'{hdr}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" '
            'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            f'<Override PartName="/xl/workbook.xml" ContentType="{ct_main}.sheet.main+xml"/>'
            f'<Override PartName="/xl/worksheets/sheet1.xml" '
            f'ContentType="{ct_main}.worksheet+xml"/></Types>'
        ),
        "_rels/.rels": (
            f'{hdr}<Relationships xmlns="{pkg}">'
            f'<Relationship Id="rId1" Type="{rel}/officeDocument" Target="xl/workbook.xml"/>'
            "</Relationships>"
        ),
        "xl/workbook.xml": (
            f"{hdr}<workbook {ns}><sheets>"
            '<sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>'
        ),
        "xl/_rels/workbook.xml.rels": (
            f'{hdr}<Relationships xmlns="{pkg}">'
            f'<Relationship Id="rId1" Type="{rel}/worksheet" Target="worksheets/sheet1.xml"/>'
            "</Relationships>"
        ),
        "xl/worksheets/sheet1.xml": sheet,
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in parts.items():
            z.writestr(name, data)
    return buf.getvalue()


def test_merges_are_listed_and_unmerged_in_one_undoable_step(tuser: Session) -> None:
    d = Doc(tuser, "real", _merged_xlsx(), "m.xlsx")
    base = f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}"
    got = tuser.get(f"{base}/merges").json()["data"]
    assert got["total"] == 2 and [(m["r0"], m["c0"], m["r1"], m["c1"]) for m in got["ranges"]] == [
        (0, 0, 1, 0),
        (2, 0, 3, 0),
    ]
    r = tuser.post(f"{base}/unmerge", json={"base_seq": 0, "fill": True})
    assert r.status_code == 200, r.text
    cells = {(c["r"], c["c"]): c["v"] for c in r.json()["data"]["cells"]}
    assert cells[(1, 0)] == {"k": "str", "s": "North"} and cells[(3, 0)] == {
        "k": "str",
        "s": "South",
    }
    assert tuser.get(f"{base}/merges").json()["data"]["total"] == 0
    assert d.undo().status_code == 200
    assert tuser.get(f"{base}/merges").json()["data"]["total"] == 2
    assert d.redo().status_code == 200
    assert tuser.get(f"{base}/merges").json()["data"]["total"] == 0


def test_merges_validate_the_sheet_and_the_base_version(tuser: Session) -> None:
    d = Doc(tuser, "real", _merged_xlsx(), "m.xlsx")
    assert tuser.get(f"/api/v1/workbooks/{d.wb}/sheets/nope/merges").status_code == 404
    bad = tuser.post(f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}/unmerge", json={"base_seq": 99})
    assert bad.status_code == 409


def test_merge_cells_asks_before_clearing_and_is_undoable(tuser: Session) -> None:
    d = Doc(tuser, "real")
    base = f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}"
    edits = [
        {"r": 40, "c": 0, "value": {"k": "str", "s": "Title"}},
        {"r": 40, "c": 1, "value": {"k": "num", "n": 2}},
    ]
    assert d.edit(edits).status_code == 200
    box = {"sheet_id": d.sheet, "r0": 40, "c0": 0, "r1": 40, "c1": 2}

    def merge(seq: int, rng: dict = box, **kw: object):
        return tuser.post(f"{base}/merge", json={"base_seq": seq, "range": rng, **kw})

    r = merge(1)
    assert r.status_code == 409
    assert [x["code"] for x in r.json()["error"]["details"]] == ["merge.would_clear"]
    assert tuser.get(f"{base}/merges").json()["data"]["total"] == 0  # a refusal changes nothing
    done = merge(1, confirm_clear=True)
    assert done.status_code == 200, done.text
    got = tuser.get(f"{base}/merges").json()["data"]
    assert got["total"] == 1 and (got["ranges"][0]["r0"], got["ranges"][0]["c1"]) == (40, 2)
    again = merge(2, confirm_clear=True)  # now the range crosses a merge
    assert again.status_code == 409
    assert again.json()["error"]["details"][0]["code"] == "merge.overlaps"
    assert merge(2, {**box, "c1": 0}).status_code == 400  # one cell
    assert d.undo().status_code == 200
    assert tuser.get(f"{base}/merges").json()["data"]["total"] == 0
    params = {"r0": 40, "c0": 0, "rows": 1, "cols": 3}
    cells = tuser.get(f"{base}/cells", params=params).json()["data"]["cells"]
    assert {(c["r"], c["c"]) for c in cells} == {(40, 0), (40, 1)}  # the emptied cell is back
    assert d.redo().status_code == 200
    assert tuser.get(f"{base}/merges").json()["data"]["total"] == 1


def test_row_heights_are_set_listed_and_undone_in_one_step(tuser: Session) -> None:
    d = Doc(tuser, "real")
    url = f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}/row-heights"
    assert tuser.get(url).json()["data"]["row_heights"] == {}
    r = tuser.put(url, json={"base_seq": 0, "rows": [2, 4], "height": 40})
    assert r.status_code == 200, r.text
    assert tuser.get(url).json()["data"]["row_heights"] == {"2": 40.0, "4": 40.0}
    assert tuser.put(url, json={"base_seq": 1, "rows": [2, 4], "height": 40}).status_code == 409
    assert tuser.put(url, json={"base_seq": 1, "rows": [2], "height": None}).status_code == 200
    assert tuser.get(url).json()["data"]["row_heights"] == {"4": 40.0}
    for bad in ({"rows": [1], "height": 2}, {"rows": [1], "height": 900}, {"rows": []}):
        assert tuser.put(url, json={"base_seq": 2, **bad}).status_code == 400
    assert tuser.put(url, json={"base_seq": 2, "rows": [-1], "height": 20}).status_code == 400
    assert d.undo().status_code == 200 and d.undo().status_code == 200
    assert tuser.get(url).json()["data"]["row_heights"] == {}
    assert d.redo().status_code == 200
    assert tuser.get(url).json()["data"]["row_heights"] == {"2": 40.0, "4": 40.0}
    assert tuser.get(f"/api/v1/workbooks/{d.wb}/sheets/nope/row-heights").status_code == 404


def test_borders_are_set_by_preset_seen_in_the_styles_and_undone(tuser: Session) -> None:
    d = Doc(tuser, "real")
    base = f"/api/v1/workbooks/{d.wb}"
    box = {"sheet_id": d.sheet, "r0": 0, "c0": 0, "r1": 1, "c1": 1}
    change = {"borders": {"preset": "outer", "style": "medium", "color": "#cc0000"}}
    fmt = f"{base}/sheets/{d.sheet}/format"
    r = tuser.post(fmt, json={"base_seq": 0, "range": box, "change": change})
    assert r.status_code == 200, r.text

    def style_of(row: int, col: int) -> dict:
        params = {"r0": row, "c0": col, "rows": 1, "cols": 1}
        cells = tuser.get(f"{base}/sheets/{d.sheet}/cells", params=params).json()["data"]["cells"]
        sid = next(c["s"] for c in cells if (c["r"], c["c"]) == (row, col))
        return tuser.get(f"{base}/styles", params={"ids": str(sid)}).json()["data"][0]

    corner = style_of(0, 0)
    # sheets read right to left: the first column is on the screen's right-hand side
    assert corner["border_right"] == {"style": "medium", "color": "#CC0000"}
    assert corner["border_top"]["style"] == "medium" and corner["border_left"] is None
    assert style_of(1, 1)["border_bottom"] == {"style": "medium", "color": "#CC0000"}
    bad = {"borders": {"preset": "all", "style": "wavy"}}
    assert tuser.post(fmt, json={"base_seq": 1, "range": box, "change": bad}).status_code == 400
    assert d.undo().status_code == 200
    params = {"r0": 0, "c0": 0, "rows": 1, "cols": 1}
    cells = tuser.get(f"{base}/sheets/{d.sheet}/cells", params=params).json()["data"]["cells"]
    sid = next((c.get("s") for c in cells if (c["r"], c["c"]) == (0, 0)), None)
    if sid:
        back = tuser.get(f"{base}/styles", params={"ids": str(sid)}).json()["data"][0]
        assert back["border_right"] is None


# ------------------------------------------------------------------------------ explain a cell
def test_explain_a_cell_with_an_error(tuser: Session) -> None:
    d = Doc(tuser, "real")
    assert d.edit([{"r": 0, "c": 8, "formula": "=SUMM(1,2)"}]).status_code == 200
    base = f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}/cells"
    r = tuser.get(f"{base}/0/8/explain")
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["error"] == "#NAME?" and data["sheet_id"] == d.sheet and data["formula"]
    assert data["causes"] == [
        {
            "kind": "unknown_function",
            "sheet_id": None,
            "r": None,
            "c": None,
            "detail": {"function": "SUMM"},
        }
    ]
    plain = tuser.get(f"{base}/0/0/explain").json()["data"]
    assert plain["error"] is None and plain["causes"] == []
    assert tuser.get(f"{base}/0/99999/explain").status_code == 400
    assert tuser.get(f"/api/v1/workbooks/{d.wb}/sheets/nope/cells/0/0/explain").status_code == 404


# ------------------------------------------------------------------------------------- tools
SORT_TOOL: dict[str, Any] = {
    "name": "مرتب‌سازی",
    "description": "sort by one column",
    "pipeline": {
        "name": "p",
        "input_kind": "sheet_range",
        "steps": [
            {
                "type": "sort",
                "params": {"keys": [{"column": {"$input": "col"}, "direction": "desc"}]},
            }
        ],
    },
    "inputs": [{"name": "col", "kind": "column", "label": "ستون"}],
}


def test_tool_crud_and_static_validation(tuser: Session) -> None:
    r = tuser.post("/api/v1/tools", json=SORT_TOOL)
    assert r.status_code == 201, r.text
    tool = r.json()["data"]
    assert tool["id"] and tool["owner_id"] and tool["created_at"]
    assert [t["id"] for t in tuser.get("/api/v1/tools").json()["data"]] == [tool["id"]]
    assert tuser.get(f"/api/v1/tools/{tool['id']}").json()["data"]["name"] == "مرتب‌سازی"

    renamed = {**SORT_TOOL, "name": "other"}
    put = tuser.put(f"/api/v1/tools/{tool['id']}", json=renamed)
    assert put.status_code == 200 and put.json()["data"]["name"] == "other"

    unknown = {**SORT_TOOL, "pipeline": {**SORT_TOOL["pipeline"], "steps": [{"type": "nope"}]}}
    bad = tuser.post("/api/v1/tools", json=unknown)
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "validation_failed"
    empty = {**SORT_TOOL, "pipeline": {**SORT_TOOL["pipeline"], "steps": []}}
    assert tuser.post("/api/v1/tools", json=empty).status_code == 400

    assert tuser.delete(f"/api/v1/tools/{tool['id']}").status_code == 204
    assert tuser.get(f"/api/v1/tools/{tool['id']}").status_code == 404


def _run(tuser: Session, tool_id: str, d: Doc, inputs: dict[str, Any], base_seq: int = 0) -> Any:
    body = {
        "workbook_id": d.wb,
        "base_seq": base_seq,
        "inputs": inputs,
        "target": {
            "kind": "sheet_range",
            "range": {"sheet_id": d.sheet, "r0": 0, "c0": 0, "r1": 2, "c1": 2},
        },
    }
    return tuser.post(f"/api/v1/tools/{tool_id}/run", json=body)


def test_running_a_tool_makes_an_undoable_history_entry(tuser: Session) -> None:
    d = Doc(tuser, "real")
    tid = tuser.post("/api/v1/tools", json=SORT_TOOL).json()["data"]["id"]
    before = d.cells()
    r = _run(tuser, tid, d, {"col": "تعداد"})
    assert r.status_code == 202, r.text
    job = wait_job(tuser, r.json()["data"]["id"])
    assert job["status"] == "succeeded", job
    assert job["result_ref"] == "1"
    after = d.cells()
    assert after[(1, 0)]["s"] == "رضا"  # 4.5 sorts first, descending

    assert d.undo().status_code == 200
    assert d.cells() == before
    assert d.redo().status_code == 200
    assert d.cells() == after


def test_a_tool_run_with_a_bad_input_changes_nothing(tuser: Session) -> None:
    d = Doc(tuser, "real")
    tid = tuser.post("/api/v1/tools", json=SORT_TOOL).json()["data"]["id"]
    before = d.cells()
    job = wait_job(tuser, _run(tuser, tid, d, {"col": "no such column"}).json()["data"]["id"])
    assert job["status"] == "failed", job
    assert d.cells() == before and d.history().json()["data"] == []
    stale = wait_job(tuser, _run(tuser, tid, d, {"col": "تعداد"}, base_seq=7).json()["data"]["id"])
    assert stale["status"] == "failed"


# ------------------------------------------------------------------- table history + export
def _table_op(tid: str, typ: str, **params: Any) -> dict[str, Any]:
    return {"type": typ, "target": {"kind": "data_table", "table_id": tid}, "params": params}


def _qty(s: Session, tid: str) -> list[Any]:
    rows = s.get(f"/api/v1/tables/{tid}/rows").json()["data"]["rows"]
    return [r[1] for r in rows]


def _table_job(s: Session, tid: str, body: dict[str, Any]) -> dict[str, Any]:
    r = s.post(f"/api/v1/tables/{tid}/operations", json=body)
    assert r.status_code == 202, r.text
    return dict(wait_job(s, r.json()["data"]["id"]))


def test_table_operation_undo_redo_and_version_pointer(tuser: Session) -> None:
    t = _make(tuser, _ws(tuser))
    assert _qty(tuser, t.id) == [3, 1, 2]
    sort = _table_op(t.id, "sort", keys=[{"column": "qty", "direction": "asc"}])

    pv = tuser.post(f"/api/v1/tables/{t.id}/operations/preview", json=sort)
    assert pv.status_code == 200, pv.text
    assert [r[1] for r in pv.json()["data"]["rows"]] == [1, 2, 3]
    assert _qty(tuser, t.id) == [3, 1, 2]  # a preview changes nothing

    job = _table_job(tuser, t.id, {"operation": sort, "base_seq": 0})
    assert job["status"] == "succeeded" and job["result_ref"] == "1", job
    assert _qty(tuser, t.id) == [1, 2, 3]
    assert tuser.get(f"/api/v1/tables/{t.id}").json()["data"]["version"] == 2

    un = tuser.post(f"/api/v1/tables/{t.id}/undo")
    assert un.status_code == 200, un.text
    assert un.json()["data"]["table"]["version"] == 1 and _qty(tuser, t.id) == [3, 1, 2]
    assert tuser.post(f"/api/v1/tables/{t.id}/undo").status_code == 409  # nothing left
    re_ = tuser.post(f"/api/v1/tables/{t.id}/redo")
    assert re_.status_code == 200 and _qty(tuser, t.id) == [1, 2, 3]
    hist = tuser.get(f"/api/v1/tables/{t.id}/history").json()["data"]
    assert [h["seq"] for h in hist] == [1] and hist[0]["undone"] is False


def test_a_destructive_table_operation_needs_confirmation_and_stale_base_is_refused(
    tuser: Session,
) -> None:
    ws = _ws(tuser)
    r = tuser.post(
        f"/api/v1/workspaces/{ws}/tables",
        json={"name": "D", "columns": COLS, "rows": [["a", 1], ["a", 1], ["b", 2]]},
    )
    t = DataTable.model_validate(r.json()["data"])
    dedupe = _table_op(t.id, "remove_duplicates", columns=["name"])
    body = {"operation": dedupe, "base_seq": 0}
    plain = tuser.post(f"/api/v1/tables/{t.id}/operations", json=body)
    assert plain.status_code == 409
    assert plain.json()["error"]["details"][0]["code"] == "operation.confirm_required"
    ok_ = _table_job(tuser, t.id, {"operation": dedupe, "base_seq": 0, "confirm_destructive": True})
    assert ok_["status"] == "succeeded", ok_
    assert tuser.get(f"/api/v1/tables/{t.id}").json()["data"]["row_count"] == 2
    stale = _table_job(
        tuser, t.id, {"operation": dedupe, "base_seq": 0, "confirm_destructive": True}
    )
    assert stale["status"] == "failed"  # the client had not seen entry 1
    nil = "00000000-0000-0000-0000-000000000000"
    wrong = {**dedupe, "target": {"kind": "data_table", "table_id": nil}}
    bad = tuser.post(f"/api/v1/tables/{t.id}/operations/preview", json=wrong)
    assert bad.status_code == 400


def test_a_new_operation_discards_the_redo_tail(tuser: Session) -> None:
    t = _make(tuser, _ws(tuser))
    asc = _table_op(t.id, "sort", keys=[{"column": "qty", "direction": "asc"}])
    desc = _table_op(t.id, "sort", keys=[{"column": "qty", "direction": "desc"}])
    assert _table_job(tuser, t.id, {"operation": asc, "base_seq": 0})["status"] == "succeeded"
    assert tuser.post(f"/api/v1/tables/{t.id}/undo").status_code == 200
    assert _table_job(tuser, t.id, {"operation": desc, "base_seq": 0})["status"] == "succeeded"
    assert _qty(tuser, t.id) == [3, 2, 1]
    assert tuser.post(f"/api/v1/tables/{t.id}/redo").status_code == 409  # the tail is gone
    assert [h["seq"] for h in tuser.get(f"/api/v1/tables/{t.id}/history").json()["data"]] == [2]


def test_table_csv_export(tuser: Session) -> None:
    ws = _ws(tuser)
    rows = [["=1+1", 1], ["علی", 2]]
    r = tuser.post(
        f"/api/v1/workspaces/{ws}/tables", json={"name": "E/x", "columns": COLS, "rows": rows}
    )
    t = DataTable.model_validate(r.json()["data"])
    job = tuser.post(f"/api/v1/tables/{t.id}/export", json={"format": "csv"})
    assert job.status_code == 202, job.text
    done = wait_job(tuser, job.json()["data"]["id"])
    assert done["status"] == "succeeded", done
    dl = tuser.get(f"/api/v1/files/{done['result_ref']}/download")
    text = dl.content.decode("utf-8-sig").splitlines()
    assert text == ["name,qty", "'=1+1,1", "علی,2"]
    rep = tuser.get(f"/api/v1/jobs/{done['id']}/compatibility").json()["data"]
    assert [i["code"] for i in rep["items"]] == ["csv.formula_text_neutralized"]
    assert tuser.post(f"/api/v1/tables/{t.id}/export", json={"format": "xlsx"}).status_code == 400


# ------------------------------------------------------- multi-input tools (contract 0.8.0)
JOIN_TOOL: dict[str, Any] = {
    "name": "join with lookup",
    "pipeline": {
        "name": "p",
        "input_kind": "sheet_range",
        "steps": [
            {
                "type": "join",
                "params": {"left_on": [{"$input": "key"}], "right_on": ["name"]},
                "extra_target_inputs": ["lookup"],
            }
        ],
    },
    "inputs": [
        {"name": "key", "kind": "column", "label": "key"},
        {"name": "lookup", "kind": "table", "label": "lookup table"},
    ],
}


def test_a_tool_with_a_table_input_is_saved_and_returned_unchanged(tuser: Session) -> None:
    r = tuser.post("/api/v1/tools", json=JOIN_TOOL)
    assert r.status_code == 201, r.text
    got = tuser.get(f"/api/v1/tools/{r.json()['data']['id']}").json()["data"]
    assert got["pipeline"]["steps"][0]["extra_target_inputs"] == ["lookup"]
    assert got["inputs"][1]["kind"] == "table"


def test_a_tool_whose_table_input_is_wired_wrongly_is_refused_at_save_time(tuser: Session) -> None:
    broken = {**JOIN_TOOL, "inputs": [JOIN_TOOL["inputs"][0]]}  # 'lookup' is not declared
    r = tuser.post("/api/v1/tools", json=broken)
    assert r.status_code == 400 and r.json()["error"]["code"] == "validation_failed"
    paths = [d["path"] for d in r.json()["error"]["details"]]
    assert "/pipeline/steps/0/extra_target_inputs" in paths
    step = {**JOIN_TOOL["pipeline"]["steps"][0], "extra_target_inputs": []}
    no_second_table = {**JOIN_TOOL, "pipeline": {**JOIN_TOOL["pipeline"], "steps": [step]}}
    r2 = tuser.post("/api/v1/tools", json=no_second_table)
    assert r2.status_code == 400
    assert "/pipeline/steps/0/extra_targets" in [d["path"] for d in r2.json()["error"]["details"]]


def test_a_workbook_run_of_a_table_producing_tool_is_refused_before_it_runs(tuser: Session) -> None:
    ws = _ws(tuser)
    lookup = _make(tuser, ws)
    d = Doc(tuser, "real")
    tid = tuser.post("/api/v1/tools", json=JOIN_TOOL).json()["data"]["id"]
    before_cells = d.cells()
    inputs = {"key": "نام", "lookup": {"kind": "data_table", "table_id": lookup.id}}
    job = wait_job(tuser, _run(tuser, tid, d, inputs).json()["data"]["id"])
    assert job["status"] == "failed" and job["error"]["code"] == "operation_conflict", job
    assert d.cells() == before_cells and d.history().json()["data"] == []
    # nothing was created by the refused run: the workspace still holds only the lookup table
    tables = tuser.get(f"/api/v1/workspaces/{ws}/tables").json()["data"]
    assert [t["id"] for t in tables] == [lookup.id]


# ------------------------------------------------------------ saved tools on Data Tables
TABLE_TOOL: dict[str, Any] = {
    "name": "filter then sort",
    "pipeline": {
        "name": "p",
        "input_kind": "data_table",
        "steps": [
            {
                "type": "filter",
                "params": {
                    "where": {
                        "kind": "condition",
                        "column": {"$input": "col"},
                        "op": "gt",
                        "value": {"$input": "min"},
                    }
                },
            },
            {
                "type": "sort",
                "params": {"keys": [{"column": {"$input": "col"}, "direction": "asc"}]},
            },
        ],
    },
    "inputs": [
        {"name": "col", "kind": "column", "label": "column"},
        {"name": "min", "kind": "value", "label": "minimum"},
    ],
}


GROUP_STEP = {
    "type": "group_aggregate",
    "params": {"by": ["name"], "aggregations": [{"column": "qty", "fn": "sum"}]},
}


def _table_tool_run(
    s: Session, tid: str, tool_id: str, inputs: dict[str, Any], base_seq: int = 0
) -> dict[str, Any]:
    r = s.post(
        f"/api/v1/tables/{tid}/tools/{tool_id}/run", json={"inputs": inputs, "base_seq": base_seq}
    )
    assert r.status_code == 202, r.text
    return dict(wait_job(s, r.json()["data"]["id"]))


def test_a_data_table_tool_can_be_saved_and_run_with_one_undoable_entry_per_step(
    tuser: Session,
) -> None:
    t = _make(tuser, _ws(tuser))
    saved = tuser.post("/api/v1/tools", json=TABLE_TOOL)
    assert saved.status_code == 201, (
        saved.text
    )  # used to be refused: the check assumed a sheet range
    tool_id = saved.json()["data"]["id"]

    job = _table_tool_run(tuser, t.id, tool_id, {"col": "qty", "min": 1})
    assert job["status"] == "succeeded" and job["result_ref"] == "2", job
    assert _qty(tuser, t.id) == [2, 3]  # qty > 1, ascending
    assert tuser.get(f"/api/v1/tables/{t.id}").json()["data"]["version"] == 3
    hist = tuser.get(f"/api/v1/tables/{t.id}/history").json()["data"]
    # newest first, like every history listing
    assert [h["seq"] for h in hist] == [2, 1]
    assert [h["operation"]["type"] for h in hist] == ["sort", "filter"]

    assert tuser.post(f"/api/v1/tables/{t.id}/undo").status_code == 200  # only the sort goes away
    assert _qty(tuser, t.id) == [3, 2]
    assert tuser.post(f"/api/v1/tables/{t.id}/undo").status_code == 200
    assert _qty(tuser, t.id) == [3, 1, 2]
    assert tuser.post(f"/api/v1/tables/{t.id}/redo").status_code == 200
    assert tuser.post(f"/api/v1/tables/{t.id}/redo").status_code == 200
    assert _qty(tuser, t.id) == [2, 3]


def test_a_failing_data_table_tool_run_keeps_nothing(tuser: Session) -> None:
    t = _make(tuser, _ws(tuser))
    tool_id = tuser.post("/api/v1/tools", json=TABLE_TOOL).json()["data"]["id"]
    bad = _table_tool_run(tuser, t.id, tool_id, {"col": "no such column", "min": 1})
    assert bad["status"] == "failed" and bad["error"]["code"] == "validation_failed", bad
    missing = _table_tool_run(
        tuser, t.id, tool_id, {"col": "qty"}
    )  # required input 'min' is absent
    assert missing["status"] == "failed", missing
    stale = _table_tool_run(tuser, t.id, tool_id, {"col": "qty", "min": 1}, base_seq=9)
    assert stale["status"] == "failed", stale
    assert _qty(tuser, t.id) == [3, 1, 2]
    assert tuser.get(f"/api/v1/tables/{t.id}").json()["data"]["version"] == 1
    assert tuser.get(f"/api/v1/tables/{t.id}/history").json()["data"] == []


def test_a_run_with_a_missing_or_wrong_input_is_a_validation_error_not_a_crash(
    tuser: Session,
) -> None:
    t = _make(tuser, _ws(tuser))
    tool_id = tuser.post("/api/v1/tools", json=TABLE_TOOL).json()["data"]["id"]
    missing = _table_tool_run(tuser, t.id, tool_id, {"col": "qty"})  # the required 'min' is absent
    assert missing["status"] == "failed" and missing["error"]["code"] == "validation_failed", (
        missing
    )
    assert [d["path"] for d in missing["error"]["details"]] == ["/inputs/min"]
    assert _qty(tuser, t.id) == [3, 1, 2]


def test_a_data_table_tool_never_runs_on_the_wrong_kind_of_target(tuser: Session) -> None:
    t = _make(tuser, _ws(tuser))
    sheet_tool = tuser.post("/api/v1/tools", json=SORT_TOOL).json()["data"]["id"]
    job = _table_tool_run(tuser, t.id, sheet_tool, {"col": "qty"})
    assert job["status"] == "failed" and job["error"]["code"] == "validation_failed", job
    d = Doc(tuser, "real")
    table_tool = tuser.post("/api/v1/tools", json=TABLE_TOOL).json()["data"]["id"]
    on_sheet = wait_job(
        tuser, _run(tuser, table_tool, d, {"col": "qty", "min": 1}).json()["data"]["id"]
    )
    assert on_sheet["status"] == "failed", on_sheet
    assert _qty(tuser, t.id) == [3, 1, 2]


def test_a_data_table_tool_that_ends_in_a_table_creating_step_adds_that_table(
    tuser: Session,
) -> None:
    ws = _ws(tuser)
    t = _make(tuser, ws)
    group = {
        **TABLE_TOOL,
        "inputs": [],
        "pipeline": {"name": "p", "input_kind": "data_table", "steps": [GROUP_STEP]},
    }
    saved = tuser.post("/api/v1/tools", json=group)
    assert saved.status_code == 201, saved.text
    job = _table_tool_run(tuser, t.id, saved.json()["data"]["id"], {})
    assert job["status"] == "succeeded", job.get("error")
    tables = tuser.get(f"/api/v1/workspaces/{ws}/tables").json()["data"]
    created = next(x for x in tables if x["id"] != t.id)
    assert job["result_ref"] == created["id"]  # the new table, not a history seq
    assert (
        tuser.get(f"/api/v1/tables/{t.id}/history").json()["data"] == []
    )  # the source did not change
    assert _qty(tuser, t.id) == [3, 1, 2]


# -------------------------------------- saved-tool lifecycle: versions, defaults, concurrency
def _tool(name: str, **over: Any) -> dict[str, Any]:
    return {**TABLE_TOOL, "name": name, **over}


def test_a_tool_has_a_version_that_each_update_bumps_and_keeps_the_old_definition(
    tuser: Session,
) -> None:
    created = tuser.post("/api/v1/tools", json=_tool("v1")).json()["data"]
    assert created["version"] == 1 and created["updated_at"]
    tid = created["id"]

    r2 = tuser.put(f"/api/v1/tools/{tid}", json=_tool("v2", version=1))
    assert (
        r2.status_code == 200
        and r2.json()["data"]["version"] == 2
        and r2.json()["data"]["name"] == "v2"
    )
    r3 = tuser.put(
        f"/api/v1/tools/{tid}", json=_tool("v3")
    )  # no version named: the check is skipped
    assert r3.json()["data"]["version"] == 3

    assert tuser.get(f"/api/v1/tools/{tid}").json()["data"]["name"] == "v3"
    older = tuser.get(f"/api/v1/tools/{tid}/versions").json()["data"]
    assert [(t["version"], t["name"]) for t in older] == [
        (2, "v2"),
        (1, "v1"),
    ]  # newest first, current excluded
    assert all(t["id"] == tid for t in older)
    one = tuser.get(f"/api/v1/tools/{tid}/versions/1").json()["data"]
    assert one["name"] == "v1" and one["pipeline"]["steps"][0]["type"] == "filter"
    assert (
        tuser.get(f"/api/v1/tools/{tid}/versions/3").json()["data"]["name"] == "v3"
    )  # the current one
    assert tuser.get(f"/api/v1/tools/{tid}/versions/9").status_code == 404
    assert tuser.get(f"/api/v1/tools/{tid}/versions/0").status_code == 404
    # a restore is an ordinary update with the old definition
    restored = tuser.put(f"/api/v1/tools/{tid}", json={**one, "version": 3}).json()["data"]
    assert restored["name"] == "v1" and restored["version"] == 4
    assert len(tuser.get("/api/v1/tools").json()["data"]) == 1  # versions are not extra tools


def test_an_edit_made_from_a_stale_version_is_refused_and_changes_nothing(tuser: Session) -> None:
    tid = tuser.post("/api/v1/tools", json=_tool("v1")).json()["data"]["id"]
    assert tuser.put(f"/api/v1/tools/{tid}", json=_tool("mine", version=1)).status_code == 200
    stale = tuser.put(f"/api/v1/tools/{tid}", json=_tool("theirs", version=1))
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "version_conflict"
    assert stale.json()["error"]["details"][0]["code"] == "tool.version_conflict"
    now = tuser.get(f"/api/v1/tools/{tid}").json()["data"]
    assert (now["name"], now["version"]) == ("mine", 2)
    assert len(tuser.get(f"/api/v1/tools/{tid}/versions").json()["data"]) == 1  # no phantom version
    invalid = tuser.put(
        f"/api/v1/tools/{tid}",
        json={**_tool("bad"), "pipeline": {**TABLE_TOOL["pipeline"], "steps": []}, "version": 2},
    )
    assert invalid.status_code == 400
    assert (
        tuser.get(f"/api/v1/tools/{tid}").json()["data"]["version"] == 2
    )  # a refused edit does not burn a version


def test_two_editors_saving_at_once_get_exactly_one_winner(tuser: Session) -> None:
    from concurrent.futures import ThreadPoolExecutor

    tid = tuser.post("/api/v1/tools", json=_tool("v1")).json()["data"]["id"]

    def save(n: int) -> int:
        return tuser.put(f"/api/v1/tools/{tid}", json=_tool(f"editor {n}", version=1)).status_code

    with ThreadPoolExecutor(max_workers=4) as pool:
        codes = sorted(pool.map(save, range(4)))
    assert codes == [200, 409, 409, 409]
    assert tuser.get(f"/api/v1/tools/{tid}").json()["data"]["version"] == 2


def test_a_run_can_pin_the_version_it_was_reviewed_at(tuser: Session) -> None:
    t = _make(tuser, _ws(tuser))
    tid = tuser.post("/api/v1/tools", json=_tool("v1")).json()["data"]["id"]
    tuser.put(f"/api/v1/tools/{tid}", json=_tool("v2", version=1))
    run = lambda v: tuser.post(  # noqa: E731
        f"/api/v1/tables/{t.id}/tools/{tid}/run",
        json={"inputs": {"col": "qty", "min": 1}, "base_seq": 0, "tool_version": v},
    )
    stale = wait_job(tuser, run(1).json()["data"]["id"])
    assert stale["status"] == "failed" and stale["error"]["code"] == "version_conflict", stale
    assert _qty(tuser, t.id) == [3, 1, 2]  # nothing ran
    ok_ = wait_job(tuser, run(2).json()["data"]["id"])
    assert ok_["status"] == "succeeded" and _qty(tuser, t.id) == [2, 3]


def test_an_input_default_fills_in_what_the_run_leaves_out(tuser: Session) -> None:
    t = _make(tuser, _ws(tuser))
    with_default = _tool(
        "d",
        inputs=[
            TABLE_TOOL["inputs"][0],
            {**TABLE_TOOL["inputs"][1], "required": False, "default": 1},
        ],
    )
    tid = tuser.post("/api/v1/tools", json=with_default).json()["data"]["id"]
    assert tuser.get(f"/api/v1/tools/{tid}").json()["data"]["inputs"][1]["default"] == 1
    job = _table_tool_run(
        tuser, t.id, tid, {"col": "qty"}
    )  # 'min' is left out: the default (1) applies
    assert job["status"] == "succeeded", job
    assert _qty(tuser, t.id) == [2, 3]
    bad = _tool(
        "bad", inputs=[{**TABLE_TOOL["inputs"][0], "default": ["x"]}, TABLE_TOOL["inputs"][1]]
    )
    refused = tuser.post("/api/v1/tools", json=bad)
    assert refused.status_code == 400
    assert "/inputs/0/default" in [d["path"] for d in refused.json()["error"]["details"]]


def test_deleting_a_tool_takes_its_versions_with_it(tuser: Session) -> None:
    # (another user never sees them: isolation_cases.py runs each version route as a second user)
    tid = tuser.post("/api/v1/tools", json=_tool("v1")).json()["data"]["id"]
    tuser.put(f"/api/v1/tools/{tid}", json=_tool("v2", version=1))
    assert tuser.get(f"/api/v1/tools/{tid}/versions/1").status_code == 200
    assert tuser.delete(f"/api/v1/tools/{tid}").status_code == 204
    assert tuser.get(f"/api/v1/tools/{tid}").status_code == 404
    assert tuser.get(f"/api/v1/tools/{tid}/versions").status_code == 404
    assert tuser.get(f"/api/v1/tools/{tid}/versions/1").status_code == 404


# ---------------------------------------------------- map_values through the API
def _lookup_table(s: Session, ws: str) -> DataTable:
    cols = [{"name": "name", "dtype": "string"}, {"name": "label", "dtype": "string"}]
    rows = [["علی", "A"], ["رضا", "B"]]
    r = s.post(f"/api/v1/workspaces/{ws}/tables", json={"name": "L", "columns": cols, "rows": rows})
    assert r.status_code == 201, r.text
    return DataTable.model_validate(r.json()["data"])


def _names(s: Session, tid: str, col: int = 0) -> list[Any]:
    return [r[col] for r in s.get(f"/api/v1/tables/{tid}/rows").json()["data"]["rows"]]


def test_map_values_previews_runs_and_undoes_with_a_second_table(tuser: Session) -> None:
    ws = _ws(tuser)
    t, lk = _make(tuser, ws), _lookup_table(tuser, ws)
    op = {
        "type": "map_values",
        "target": {"kind": "data_table", "table_id": t.id},
        "params": {
            "column": "name",
            "lookup_key": "name",
            "lookup_value": "label",
            "output": "replace",
        },
        "extra_targets": [{"kind": "data_table", "table_id": lk.id}],
    }
    pv = tuser.post(f"/api/v1/tables/{t.id}/operations/preview", json=op)
    assert pv.status_code == 200, pv.text
    previewed = [r[0] for r in pv.json()["data"]["rows"]]
    assert previewed == ["A", "B", "ب"] and _names(tuser, t.id) == [
        "علی",
        "رضا",
        "ب",
    ]  # a preview changes nothing

    job = _table_job(tuser, t.id, {"operation": op, "base_seq": 0})
    assert job["status"] == "succeeded", job
    assert _names(tuser, t.id) == previewed  # the preview showed exactly what the run wrote
    assert tuser.post(f"/api/v1/tables/{t.id}/undo").status_code == 200
    assert _names(tuser, t.id) == ["علی", "رضا", "ب"]


def test_a_saved_tool_with_a_table_input_translates_any_table_it_is_pointed_at(
    tuser: Session,
) -> None:
    ws = _ws(tuser)
    first, second, lk = _make(tuser, ws), _make(tuser, ws), _lookup_table(tuser, ws)
    tool = {
        "name": "translate names",
        "pipeline": {
            "name": "p",
            "input_kind": "data_table",
            "steps": [
                {
                    "type": "map_values",
                    "params": {
                        "column": {"$input": "col"},
                        "lookup_key": "name",
                        "lookup_value": "label",
                        "output": "new_column",
                        "output_name": "label",
                        "unmatched": "constant",
                        "unmatched_value": {"$input": "other"},
                    },
                    "extra_target_inputs": ["lookup"],
                }
            ],
        },
        "inputs": [
            {"name": "col", "kind": "column", "label": "column"},
            {
                "name": "other",
                "kind": "value",
                "label": "for unknown names",
                "required": False,
                "default": "?",
            },
            {"name": "lookup", "kind": "table", "label": "lookup table"},
        ],
    }
    saved = tuser.post("/api/v1/tools", json=tool)
    assert saved.status_code == 201, saved.text
    tid = saved.json()["data"]["id"]
    table_ref = {"kind": "data_table", "table_id": lk.id}
    for target in (first, second):  # the same saved tool, two different datasets
        job = _table_tool_run(tuser, target.id, tid, {"col": "name", "lookup": table_ref})
        assert job["status"] == "succeeded", job
        assert _names(tuser, target.id, 2) == ["A", "B", "?"]  # the default fills the unknown "ب"
    missing = _table_tool_run(tuser, first.id, tid, {"col": "name"}, base_seq=1)
    assert missing["status"] == "failed" and missing["error"]["code"] == "validation_failed", (
        missing
    )


# ------------------------------------------ operations that create a new table (API)
def _op(table_id: str, type_: str, extra: list[str] | None = None, **params: Any) -> dict[str, Any]:
    return {
        "type": type_,
        "target": {"kind": "data_table", "table_id": table_id},
        "params": params,
        "extra_targets": [{"kind": "data_table", "table_id": x} for x in extra or []],
    }


def _tables(s: Session, ws: str) -> list[dict[str, Any]]:
    return list(s.get(f"/api/v1/workspaces/{ws}/tables").json()["data"])


def _rows(s: Session, tid: str) -> list[list[Any]]:
    return list(s.get(f"/api/v1/tables/{tid}/rows").json()["data"]["rows"])


def _new_table(s: Session, ws: str, name: str, rows: list[list[Any]]) -> dict[str, Any]:
    r = s.post(
        f"/api/v1/workspaces/{ws}/tables", json={"name": name, "columns": COLS, "rows": rows}
    )
    assert r.status_code == 201, r.text
    return dict(r.json()["data"])


def test_compare_tables_makes_a_report_table_and_leaves_both_inputs_alone(tuser: Session) -> None:
    ws = _ws(tuser)
    old = _make(tuser, ws)
    new = _new_table(tuser, ws, "N", [["علی", 3], ["رضا", 5], ["نو", 9]])
    job = _table_job(
        tuser,
        old.id,
        {
            "operation": _op(
                old.id, "compare_tables", [new["id"]], keys=["name"], other_keys=["name"]
            ),
            "base_seq": 0,
        },
    )
    assert job["status"] == "succeeded", job.get("error")
    report_id = job["result_ref"]
    assert report_id not in (old.id, new["id"])
    report = tuser.get(f"/api/v1/tables/{report_id}").json()["data"]
    assert report["workspace_id"] == ws and report["name"].endswith(
        " — T"
    )  # "<operation> — <source>"
    assert [(r[0], r[1], r[2]) for r in _rows(tuser, report_id)] == [
        ("رضا", "changed", "qty"),
        ("ب", "removed", ""),
        ("نو", "added", ""),
    ]
    assert _qty(tuser, old.id) == [3, 1, 2] and _qty(tuser, new["id"]) == [3, 5, 9]
    assert tuser.get(f"/api/v1/tables/{old.id}/history").json()["data"] == []
    assert len(_tables(tuser, ws)) == 3


def test_join_group_pivot_and_unpivot_run_through_the_api_and_the_result_can_be_deleted(
    tuser: Session,
) -> None:
    ws = _ws(tuser)
    t = _make(tuser, ws)
    lk = _lookup_table(tuser, ws)
    before = {x["id"] for x in _tables(tuser, ws)}
    ops = {
        "join": _op(t.id, "join", [lk.id], how="left", left_on=["name"], right_on=["name"]),
        "group_aggregate": _op(
            t.id, "group_aggregate", by=["name"], aggregations=[{"column": "qty", "fn": "sum"}]
        ),
        "unpivot": _op(
            t.id,
            "unpivot",
            id_columns=["name"],
            value_columns=["qty"],
            variable_name="k",
            value_name="v",
        ),
    }
    made = {}
    for name, op in ops.items():
        pv = tuser.post(f"/api/v1/tables/{t.id}/operations/preview", json=op)
        assert pv.status_code == 200, pv.text
        job = _table_job(tuser, t.id, {"operation": op, "base_seq": 0})
        assert job["status"] == "succeeded", (name, job.get("error"))
        made[name] = job["result_ref"]
        rows = _rows(tuser, made[name])
        assert rows == pv.json()["data"]["rows"], (
            name
        )  # the preview showed exactly what the run made
    assert [r[2] for r in _rows(tuser, made["join"])] == ["A", "B", None]
    assert sorted(_rows(tuser, made["group_aggregate"])) == sorted(ROWS)
    assert len(_tables(tuser, ws)) == len(before) + 3 and _qty(tuser, t.id) == [3, 1, 2]
    # the "undo" of such an operation is deleting the table it made
    assert (
        tuser.delete(f"/api/v1/tables/{made['join']}").status_code == 409
    )  # destructive: needs ?confirm=true
    assert tuser.delete(f"/api/v1/tables/{made['join']}?confirm=true").status_code == 204
    assert tuser.get(f"/api/v1/tables/{made['join']}").status_code == 404
    assert tuser.get(f"/api/v1/tables/{made['join']}/rows").status_code == 404
    assert (
        made["join"] not in {x["id"] for x in _tables(tuser, ws)}
        and len(_tables(tuser, ws)) == len(before) + 2
    )


def test_a_failing_table_creating_operation_leaves_no_table_behind(tuser: Session) -> None:
    ws = _ws(tuser)
    t, lk = _make(tuser, ws), _lookup_table(tuser, ws)
    bad = _op(t.id, "join", [lk.id], how="left", left_on=["name"], right_on=["nope"])
    job = _table_job(tuser, t.id, {"operation": bad, "base_seq": 0})
    assert job["status"] == "failed" and job["error"]["code"] == "validation_failed", job
    ghost = _op(
        t.id,
        "join",
        ["00000000-0000-0000-0000-000000000000"],
        how="left",
        left_on=["name"],
        right_on=["name"],
    )
    assert _table_job(tuser, t.id, {"operation": ghost, "base_seq": 0})["status"] == "failed"
    assert sorted(x["id"] for x in _tables(tuser, ws)) == sorted([t.id, lk.id])


def test_a_tool_can_clean_in_place_then_build_a_new_table_in_one_transaction(
    tuser: Session,
) -> None:
    ws = _ws(tuser)
    t = _make(tuser, ws)
    tool = {
        **TABLE_TOOL,
        "inputs": TABLE_TOOL["inputs"],
        "pipeline": {
            "name": "p",
            "input_kind": "data_table",
            "steps": [TABLE_TOOL["pipeline"]["steps"][0], GROUP_STEP],
        },
    }
    tid = tuser.post("/api/v1/tools", json=tool).json()["data"]["id"]
    job = _table_tool_run(tuser, t.id, tid, {"col": "qty", "min": 1})
    assert job["status"] == "succeeded", job.get("error")
    created = next(x for x in _tables(tuser, ws) if x["id"] != t.id)
    assert job["result_ref"] == created["id"]
    assert _qty(tuser, t.id) == [3, 2]  # the filter step changed the source, one undoable entry
    assert [
        h["operation"]["type"] for h in tuser.get(f"/api/v1/tables/{t.id}/history").json()["data"]
    ] == ["filter"]
    assert sorted(_rows(tuser, created["id"])) == sorted([["علی", 3], ["ب", 2]])
    # a later failure keeps neither the filter nor the table
    t2 = _make(tuser, ws)
    broken = {
        **tool,
        "name": "broken",
        "pipeline": {
            **tool["pipeline"],
            "steps": [
                TABLE_TOOL["pipeline"]["steps"][0],
                {
                    **GROUP_STEP,
                    "params": {"by": ["zzz"], "aggregations": [{"column": "qty", "fn": "sum"}]},
                },
            ],
        },
    }
    bid = tuser.post("/api/v1/tools", json=broken)
    assert bid.status_code == 201, (
        bid.text
    )  # the unknown column of step 2 is only visible at run time
    bad = _table_tool_run(tuser, t2.id, bid.json()["data"]["id"], {"col": "qty", "min": 1})
    assert bad["status"] == "failed" and bad["error"]["code"] == "validation_failed", bad
    assert _qty(tuser, t2.id) == [3, 1, 2] and len(_tables(tuser, ws)) == 3


def test_a_creating_step_in_the_middle_of_a_tool_is_refused_before_anything_runs(
    tuser: Session,
) -> None:
    ws = _ws(tuser)
    t = _make(tuser, ws)
    mid = {
        **TABLE_TOOL,
        "inputs": [],
        "pipeline": {
            "name": "p",
            "input_kind": "data_table",
            "steps": [GROUP_STEP, {"type": "sort", "params": {"keys": [{"column": "name"}]}}],
        },
    }
    tid = tuser.post("/api/v1/tools", json=mid).json()["data"]["id"]
    job = _table_tool_run(tuser, t.id, tid, {})
    assert job["status"] == "failed" and job["error"]["code"] == "operation_conflict", job
    assert job["error"]["details"][0]["path"] == "/pipeline/steps/0/type"
    assert len(_tables(tuser, ws)) == 1 and _qty(tuser, t.id) == [3, 1, 2]


# ---------------------- table-making operations on a sheet range (they used to corrupt history)
def _sheet_op(d: Doc, type_: str, **params: Any) -> dict[str, Any]:
    rng = {"sheet_id": d.sheet, "r0": 0, "c0": 0, "r1": 2, "c1": 2}
    return {
        "base_seq": 0,
        "operation": {
            "type": type_,
            "params": params,
            "target": {"kind": "sheet_range", "range": rng},
        },
    }


def _sheet_job(s: Session, d: Doc, body: dict[str, Any]) -> dict[str, Any]:
    """200 {table} when the job finishes inline, else 202 and the job is polled: the same shape."""
    r = s.post(f"/api/v1/documents/{d.wb}/operations", json=body)
    if r.status_code == 200:
        return {"status": "succeeded", "result_ref": r.json()["data"]["table"]["id"]}
    assert r.status_code == 202, r.text
    return dict(wait_job(s, r.json()["data"]["id"]))


def test_a_table_making_operation_on_a_sheet_range_creates_a_table_and_leaves_the_sheet_alone(
    tuser: Session,
) -> None:
    d = Doc(tuser, "real")  # نام,تعداد,شهر / علی,3,تهران / رضا,4.5,شیراز
    ws = tuser.get("/api/v1/workspaces").json()["data"][0]["id"]
    before = d.cells()
    for type_, params, rows in (
        (
            "group_aggregate",
            {"by": ["شهر"], "aggregations": [{"column": "تعداد", "fn": "sum"}]},
            [["تهران", 3.0], ["شیراز", 4.5]],
        ),
        (
            "filter",
            {"where": {"kind": "condition", "column": "تعداد", "op": "gt", "value": 3}},
            [["رضا", 4.5, "شیراز"]],
        ),
    ):
        job = _sheet_job(tuser, d, _sheet_op(d, type_, **params))
        assert job["status"] == "succeeded", (type_, job.get("error"))
        made = tuser.get(f"/api/v1/tables/{job['result_ref']}").json()["data"]
        assert made["workspace_id"] == ws and made["source"]["kind"] == "sheet_range"
        assert (
            made["source"]["workbook_id"] == d.wb and made["source"]["range"]["sheet_id"] == d.sheet
        )
        assert made["name"].endswith(" — t.csv")
        assert _rows(tuser, made["id"]) == rows, type_
    assert (
        d.cells() == before and d.history().json()["data"] == []
    )  # nothing in the workbook changed
    undo = (
        d.undo()
    )  # used to be 400 delta.unsupported_kind: a history entry that could never be undone
    assert (
        undo.status_code == 409
        and undo.json()["error"]["details"][0]["code"] == "history.nothing_to_undo"
    )
    assert len(_tables(tuser, ws)) == 2


def test_a_failing_table_making_sheet_operation_leaves_nothing_and_the_history_usable(
    tuser: Session,
) -> None:
    d = Doc(tuser, "real")
    ws = tuser.get("/api/v1/workspaces").json()["data"][0]["id"]
    body = _sheet_op(
        d, "group_aggregate", by=["nope"], aggregations=[{"column": "تعداد", "fn": "sum"}]
    )
    bad = tuser.post(f"/api/v1/documents/{d.wb}/operations", json=body)
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "validation_failed", bad.text
    assert bad.json()["error"]["details"][0]["path"] == "/params/by/0"
    assert _tables(tuser, ws) == []
    # the workbook still edits and undoes normally
    assert d.edit([{"r": 0, "c": 0, "value": {"k": "str", "s": "X"}}]).status_code == 200
    assert d.undo().status_code == 200


# ---------------------------------------------------------------------- conditional formats
def _cf(sheet: str, r0: int, c0: int, r1: int, c1: int, **kw) -> dict:
    return {"ranges": [_rng(sheet, r0, c0, r1, c1)], **kw}


def test_make_a_colour_rule_see_its_look_and_undo(tuser: Session) -> None:
    d = Doc(tuser, "real")
    base = f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}"
    assert tuser.get(f"{base}/conditional-formats").json()["data"]["rules"] == []
    rule = _cf(
        d.sheet,
        0,
        0,
        9,
        0,
        kind="cellIs",
        operator="greaterThan",
        formula1="-1e9",
        fill_color="#ffc7ce",
        bold=True,
    )
    r = tuser.put(
        f"{base}/conditional-formats",
        json={"base_seq": 0, "range": _rng(d.sheet, 0, 0, 9, 0), "rule": rule},
    )
    assert r.status_code == 200, r.text
    rules = tuser.get(f"{base}/conditional-formats").json()["data"]["rules"]
    assert (
        len(rules) == 1
        and rules[0]["fill_color"] == "#FFC7CE"
        and rules[0]["ranges"][0]["sheet_id"] == d.sheet
    )
    look = tuser.get(f"{base}/conditional-look", params={"r0": 0, "c0": 0, "rows": 20, "cols": 3})
    assert look.status_code == 200, look.text
    got = look.json()["data"]
    assert got["sheet_id"] == d.sheet and all(
        c["fill_color"] == "#FFC7CE" and c["bold"] for c in got["cells"]
    )
    assert all(c["c"] == 0 for c in got["cells"])
    # a rule on part of the range takes those cells over and goes first; the rest stays
    inner = _cf(d.sheet, 2, 0, 3, 0, kind="duplicateValues", font_color="#0000ff")
    assert (
        tuser.put(
            f"{base}/conditional-formats",
            json={"base_seq": 1, "range": _rng(d.sheet, 2, 0, 3, 0), "rule": inner},
        ).status_code
        == 200
    )
    got_rules = tuser.get(f"{base}/conditional-formats").json()["data"]["rules"]
    assert [x["kind"] for x in got_rules] == ["duplicateValues", "cellIs"]
    assert sorted((r["r0"], r["r1"]) for r in got_rules[1]["ranges"]) == [(0, 1), (4, 9)]
    clear = {"base_seq": 2, "range": _rng(d.sheet, 0, 0, 9, 0), "rule": None}
    assert tuser.put(f"{base}/conditional-formats", json=clear).status_code == 200
    assert tuser.get(f"{base}/conditional-formats").json()["data"]["rules"] == []
    for _ in range(3):
        assert d.undo().status_code == 200
    assert tuser.get(f"{base}/conditional-formats").json()["data"]["rules"] == []
    assert d.redo().status_code == 200
    assert len(tuser.get(f"{base}/conditional-formats").json()["data"]["rules"]) == 1


def test_a_bad_colour_rule_is_refused_with_a_reason(tuser: Session) -> None:
    d = Doc(tuser, "real")
    url = f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}/conditional-formats"

    def put(seq=0, **kw):
        return tuser.put(
            url,
            json={
                "base_seq": seq,
                "range": _rng(d.sheet, 0, 6, 3, 6),
                "rule": _cf(d.sheet, 0, 6, 3, 6, **kw),
            },
        )

    ok_rule = {
        "kind": "cellIs",
        "operator": "greaterThan",
        "formula1": "5",
        "fill_color": "#FFFF00",
    }
    assert put(**{**ok_rule, "fill_color": "yellow"}).status_code == 400
    assert put(**{**ok_rule, "fill_color": None}).status_code == 400  # no look at all
    assert put(**{**ok_rule, "operator": "nonsense"}).status_code == 400
    assert put(**{**ok_rule, "formula1": ""}).status_code == 400
    assert put(**{**ok_rule, "operator": "between"}).status_code == 400  # second value missing
    assert put(kind="containsText", text="  ", fill_color="#FFFF00").status_code == 400
    assert put(kind="other", fill_color="#FFFF00").status_code == 400
    assert (
        tuser.put(
            url, json={"base_seq": 0, "range": _rng(d.sheet, 0, 6, 3, 6), "rule": None}
        ).status_code
        == 409
    )
    assert put(**ok_rule).status_code == 200
    assert put(1, **ok_rule).status_code == 409  # nothing would change
    assert tuser.get(f"/api/v1/workbooks/{d.wb}/sheets/nope/conditional-formats").status_code == 404


def _chart_xlsx() -> bytes:
    """A workbook whose Sheet1 has a column chart (and nothing else) in a drawing."""
    import io
    import zipfile

    base = _merged_xlsx()
    src = zipfile.ZipFile(io.BytesIO(base))
    parts = {n: src.read(n) for n in src.namelist()}
    hdr = '<?xml version="1.0" encoding="UTF-8"?>\n'
    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pkg = "http://schemas.openxmlformats.org/package/2006/relationships"
    c_ns = "http://schemas.openxmlformats.org/drawingml/2006/chart"
    xdr = "http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing"
    sheet = parts["xl/worksheets/sheet1.xml"].decode().replace(
        "</worksheet>", '<drawing xmlns:r="' + rel + '" r:id="rId1"/></worksheet>'
    )
    parts["xl/worksheets/sheet1.xml"] = sheet.encode()
    parts["xl/worksheets/_rels/sheet1.xml.rels"] = (
        f'{hdr}<Relationships xmlns="{pkg}"><Relationship Id="rId1" Type="{rel}/drawing" '
        'Target="../drawings/drawing1.xml"/></Relationships>'
    ).encode()
    parts["xl/drawings/drawing1.xml"] = (
        f'{hdr}<xdr:wsDr xmlns:xdr="{xdr}" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        "<xdr:twoCellAnchor><xdr:from><xdr:col>3</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>0</xdr:row>"
        "<xdr:rowOff>0</xdr:rowOff></xdr:from><xdr:to><xdr:col>9</xdr:col><xdr:colOff>0</xdr:colOff>"
        "<xdr:row>12</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to><xdr:graphicFrame><xdr:nvGraphicFramePr>"
        '<xdr:cNvPr id="2" name="Chart 1"/><xdr:cNvGraphicFramePr/>'
        "</xdr:nvGraphicFramePr><a:graphic>"
        f'<a:graphicData uri="{c_ns}"><c:chart xmlns:c="{c_ns}" xmlns:r="{rel}" '
        'r:id="rId1"/></a:graphicData>'
        "</a:graphic></xdr:graphicFrame><xdr:clientData/></xdr:twoCellAnchor></xdr:wsDr>"
    ).encode()
    parts["xl/drawings/_rels/drawing1.xml.rels"] = (
        f'{hdr}<Relationships xmlns="{pkg}"><Relationship Id="rId1" Type="{rel}/chart" '
        'Target="../charts/chart1.xml"/></Relationships>'
    ).encode()
    parts["xl/charts/chart1.xml"] = (
        f'{hdr}<c:chartSpace xmlns:c="{c_ns}"><c:chart><c:plotArea><c:barChart>'
        '<c:barDir val="col"/>'
        '<c:grouping val="clustered"/><c:ser><c:idx val="0"/><c:order val="0"/><c:val><c:numRef>'
        "<c:f>Sheet1!$B$2:$B$4</c:f></c:numRef></c:val></c:ser></c:barChart></c:plotArea></c:chart></c:chartSpace>"
    ).encode()
    ct = parts["[Content_Types].xml"].decode().replace(
        "</Types>",
        '<Override PartName="/xl/drawings/drawing1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.drawing+xml"/>'
        '<Override PartName="/xl/charts/chart1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.drawingml.chart+xml"/></Types>',
    )
    parts["[Content_Types].xml"] = ct.encode()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in parts.items():
            z.writestr(name, data)
    return buf.getvalue()


def test_the_charts_of_the_file_are_listed_with_live_values(tuser: Session) -> None:
    d = Doc(tuser, "real", _chart_xlsx(), "c.xlsx")
    base = f"/api/v1/workbooks/{d.wb}/sheets/{d.sheet}"
    got = tuser.get(f"{base}/objects").json()["data"]
    assert got["pivots"] == [] and len(got["charts"]) == 1
    chart = got["charts"][0]
    assert chart["type"] == "bar" and chart["anchor"]["c0"] == 3 and chart["anchor"]["r1"] == 12
    assert chart["series"][0]["values"] == [2.0, 3.0, 4.0]
    plain = Doc(tuser, "real", _merged_xlsx(), "m.xlsx")
    none = tuser.get(f"/api/v1/workbooks/{plain.wb}/sheets/{plain.sheet}/objects").json()["data"]
    assert none["charts"] == [] and none["pivots"] == []
    assert tuser.get(f"/api/v1/workbooks/{d.wb}/sheets/nope/objects").status_code == 404


def test_the_comments_of_the_file_are_listed(tuser: Session) -> None:
    import io
    import zipfile

    rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    pkg = "http://schemas.openxmlformats.org/package/2006/relationships"
    hdr = '<?xml version="1.0" encoding="UTF-8"?>\n'
    src = zipfile.ZipFile(io.BytesIO(_merged_xlsx()))
    parts = {n: src.read(n) for n in src.namelist()}
    sheet = parts["xl/worksheets/sheet1.xml"].decode().replace(
        "</worksheet>", f'<legacyDrawing xmlns:r="{rel}" r:id="rId1"/></worksheet>'
    )
    parts["xl/worksheets/sheet1.xml"] = sheet.encode()
    parts["xl/worksheets/_rels/sheet1.xml.rels"] = (
        f'{hdr}<Relationships xmlns="{pkg}"><Relationship Id="rId1" Type="{rel}/comments" '
        'Target="../comments1.xml"/></Relationships>'
    ).encode()
    parts["xl/comments1.xml"] = (
        f'{hdr}<comments xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<authors><author>Sara</author></authors><commentList><comment ref="B3" authorId="0">'
        "<text><t>Check this</t></text></comment></commentList></comments>"
    ).encode()
    ct = parts["[Content_Types].xml"].decode().replace(
        "</Types>",
        '<Override PartName="/xl/comments1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.comments+xml"/></Types>',
    )
    parts["[Content_Types].xml"] = ct.encode()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in parts.items():
            z.writestr(name, data)
    d = Doc(tuser, "real", buf.getvalue(), "c.xlsx")
    got = tuser.get(f"/api/v1/workbooks/{d.wb}/file-extras").json()["data"]
    assert got["external_links"] == []
    c = got["comments"][0]
    where = (c["r"], c["c"], c["sheet_id"])
    assert where == (2, 1, d.sheet)
    assert (c["author"], c["text"]) == ("Sara", "Check this")
    plain = Doc(tuser, "real", _merged_xlsx(), "m.xlsx")
    assert tuser.get(f"/api/v1/workbooks/{plain.wb}/file-extras").json()["data"]["comments"] == []
