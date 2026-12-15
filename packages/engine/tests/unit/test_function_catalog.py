"""The function library of the web app (apps/web/src/features/functions/catalog.json) must agree with the engine:
every function exists, its arguments fit the engine's arity, and its example gives the documented result."""
from __future__ import annotations

import json
from pathlib import Path
from xml.sax.saxutils import escape

import pytest
from gridora_contracts.models import Window
from support import make_xlsx, sheet_doc

from gridora_engine import create_engine
from gridora_engine.formula.functions import REGISTRY

CATALOG = Path(__file__).resolve().parents[4] / "apps/web/src/features/functions/catalog.json"
pytestmark = pytest.mark.skipif(not CATALOG.exists(), reason="web catalog not in this checkout")

# the sample table the examples that say "sample" refer to (shown next to them in the app)
A, B, C, D = [10, 20, 30, 40, 50], ["سیب", "گلابی", "سیب", "گلابی", "سیب"], [1, 2, 3, 4, 5], [2, 4, 5, 4, 5]
# the database table the examples that say "db" refer to (J1:L6) and their condition area (N1:N2)
DB = [("محصول", "قیمت", "تعداد"), ("سیب", 100, 5), ("گلابی", 80, 3), ("سیب", 120, 2), ("موز", 60, 10), ("گلابی", 90, 4)]
DBCOND = {1: "محصول", 2: "سیب", 4: "محصول", 5: "موز"}  # row -> text in column N
BASE = 20


def places(functions: list[dict]) -> dict[str, int]:
    """Where each example goes: one row each, but a result that spills gets ten rows to itself."""
    where, row = {}, BASE
    for fn in functions:
        where[fn["id"]] = row
        row += 10 if fn.get("spill") else 1
    return where


def load() -> dict:
    return json.loads(CATALOG.read_text(encoding="utf-8"))


def test_every_function_exists_and_its_arguments_fit_the_engine():
    cat = load()
    groups = {c["id"] for c in cat["categories"]}
    seen = set()
    for fn in cat["functions"]:
        assert fn["id"] not in seen
        seen.add(fn["id"])
        assert fn["cat"] in groups, fn["id"]
        assert fn["fa"] and fn["en"] and fn["sum"] and fn["sum_en"], fn["id"]
        spec = REGISTRY[fn["id"]]
        required = sum(1 for a in fn["args"] if not a.get("optional"))
        top = len(fn["args"])
        unlimited = any(a.get("more") for a in fn["args"])
        assert required >= spec.min_args or unlimited, f"{fn['id']}: asks for fewer arguments than the engine needs"
        assert spec.max_args == -1 or unlimited or top <= spec.max_args, f"{fn['id']}: asks for too many"
        for a in fn["args"]:
            assert a["kind"] in ("range", "number", "text", "criteria", "choice", "value", "condition")
            assert a["kind"] != "choice" or a["choices"]


def test_examples_give_the_documented_result():
    cat = load()
    rows = []
    for i in range(6):
        n = i + 1
        cells = ""
        if i < 5:
            cells = f'<c r="A{n}"><v>{A[i]}</v></c><c r="B{n}" t="inlineStr"><is><t>{B[i]}</t></is></c><c r="C{n}"><v>{C[i]}</v></c><c r="D{n}"><v>{D[i]}</v></c>'
        db = DB[i]
        cells += f'<c r="J{n}" t="inlineStr"><is><t>{db[0]}</t></is></c>' + "".join(f'<c r="{col}{n}"><v>{v}</v></c>' if i else f'<c r="{col}{n}" t="inlineStr"><is><t>{v}</t></is></c>' for col, v in zip("KL", db[1:], strict=True))
        if n in DBCOND:
            cells += f'<c r="N{n}" t="inlineStr"><is><t>{DBCOND[n]}</t></is></c>'
        rows.append(f'<row r="{n}">{cells}</row>')
    where = places(cat["functions"])
    for fn in cat["functions"]:
        r = where[fn["id"]]
        rows.append(f'<row r="{r}"><c r="A{r}"><f>{escape(fn["example"]["formula"][1:])}</f></c></row>')
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        eng = create_engine({})
        h, wb, _ = eng.import_xlsx(make_xlsx(Path(tmp) / "c.xlsx", sheet_doc("".join(rows))))
        eng.recalculate(h)
        last = max(where.values())
        got = {c.r: c.v for c in eng.get_cells(h, wb.sheets[0].id, Window(row0=BASE - 1, col0=0, rows=last - BASE + 2, cols=1)).cells}
    for fn in cat["functions"]:
        v, want = got[where[fn["id"]] - 1], fn["example"].get("result")
        assert v is not None and v.k != "err", f"{fn['id']}: {fn['example']['formula']} -> {v}"
        if fn["example"].get("volatile"):
            assert v.k == "num"
        elif isinstance(want, bool):
            assert v.k == "bool" and v.b is want, fn["id"]
        elif isinstance(want, (int, float)):
            assert v.k == "num" and v.n == pytest.approx(want, rel=1e-5, abs=1e-6), f"{fn['id']}: {v.n} != {want}"
        else:
            assert v.k == "str" and v.s == want, fn["id"]


def test_autocomplete_names_match_the_engine():
    names = CATALOG.with_name("names.json")
    assert json.loads(names.read_text(encoding="utf-8")) == sorted(REGISTRY), "regenerate apps/web/src/features/functions/names.json"


def test_every_engine_function_has_an_entry():
    ids = {f["id"] for f in load()["functions"]}
    assert sorted(set(REGISTRY) - ids) == [], "a function the engine has but the library does not explain"


def test_old_names_point_to_a_real_function():
    fns = {f["id"]: f for f in load()["functions"]}
    for fn in fns.values():
        if fn.get("legacy"):
            target = fns.get(fn["legacy"])
            assert target and not target.get("legacy"), f"{fn['id']} points to {fn['legacy']}"
        if fn.get("manual"):
            assert fn["example"].get("result") is not None, fn["id"]
