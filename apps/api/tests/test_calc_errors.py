from __future__ import annotations

import pytest

from gridora_api.main import create_app

from .conftest import PASSWORD, ScanningClient, Session, fast_settings
from .e2e_kit import Doc


@pytest.fixture
def ruser(tmp_path, make_user):
    app = create_app(fast_settings(tmp_path / "r", engine="real", dataops="real"))
    make_user("erin")
    c = ScanningClient(app, base_url="https://testserver", raise_server_exceptions=False)
    c.forbidden = []
    c.__enter__()
    r = c.post("/api/v1/auth/login", json={"username": "erin", "password": PASSWORD})
    yield Session(c, "erin", r.json()["data"]["csrf_token"])
    c.__exit__(None, None, None)


DATA = "نام,تعداد,قیمت\nخیار,10,5\nگوجه,20,7\n".encode()


def body(d, type_, params, r1=2, c1=2):
    return {
        "base_seq": 0,
        "confirm_destructive": False,
        "operation": {
            "type": type_,
            "params": params,
            "extra_targets": [],
            "target": {
                "kind": "sheet_range",
                "range": {"sheet_id": d.sheet, "r0": 0, "c0": 0, "r1": r1, "c1": c1},
            },
        },
    }


def _call(fn, *args):
    return {"kind": "call", "fn": fn, "args": list(args)}


def _col(n):
    return {"kind": "col", "name": n}


def _lit(v):
    return {"kind": "lit", "value": v}


@pytest.mark.parametrize(
    "expr",
    [
        _call("add"),
        _call("add", _col("تعداد")),
        _call("if", _col("تعداد")),
        _call("add", _col("نام"), _col("تعداد")),
        _call("year", _col("نام")),
        _call("substring", _col("نام"), _lit(1)),
        _col("نیست"),
    ],
)
def test_bad_computed_expression_is_a_400_with_detail_not_an_internal_error(ruser, expr):
    d = Doc(ruser, "real", DATA)
    op = body(d, "computed_column", {"has_header": True, "name": "x", "expr": expr})["operation"]
    r = d.s.post(f"/api/v1/documents/{d.wb}/operations/preview", json=op)
    assert r.status_code == 400, r.text
    err = r.json()["error"]
    assert err["code"] == "validation_failed"
    assert err["details"] and err["details"][0].get("path")


def test_good_computed_expression_still_previews(ruser):
    d = Doc(ruser, "real", DATA)
    e = _call("mul", _col("تعداد"), _col("قیمت"))
    op = body(d, "computed_column", {"has_header": True, "name": "x", "expr": e})["operation"]
    r = d.s.post(f"/api/v1/documents/{d.wb}/operations/preview", json=op)
    assert r.status_code == 200
    assert r.json()["data"]["rows"][0][-1] == 50.0


def test_live_sum_formula_in_a_single_cell_follows_its_inputs(ruser):
    d = Doc(ruser, "real", DATA)
    r = d.edit([{"r": 3, "c": 1, "formula": "=SUM(B2:B3)"}], base_seq=0)
    assert r.status_code == 200
    assert d.cells(rows=10)[(3, 1)]["n"] == 30.0
    r = d.edit([{"r": 1, "c": 1, "value": {"k": "num", "n": 15}}], base_seq=1)
    assert r.status_code == 200
    assert d.cells(rows=10)[(3, 1)]["n"] == 35.0
