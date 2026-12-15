"""Charts and pivot tables inside an opened xlsx file, read for display only (contract 0.22.0).

Nothing here writes: the parts stay opaque bytes in the package. A drawing part gives each chart its place on the sheet
(`twoCellAnchor` / `oneCellAnchor` / `absoluteAnchor`); the chart part gives type, title and the ranges of every series; a
pivot table part gives its location and layout and its cache definition the source. The numbers a chart shows are read
from the cells as they are now, and from the values cached in the file only when a range cannot be read.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

from ..package import xmlsafe
from ..package.parts import PackageModel, resolve_target
from .cellparse import parse_ref

EMU_PER_PX = 9525.0
_MAX_PART = 8 << 20
_MAX_POINTS = 5000
_REF = re.compile(
    r"^(?:'((?:[^']|'')+)'|([^'!]+))!\$?([A-Za-z]{1,3})\$?(\d+)(?::\$?([A-Za-z]{1,3})\$?(\d+))?$"
)
# the sheet's cells: (sheet name, r0, c0, r1, c1) -> rows of values, or None when the sheet does not exist
CellReader = Callable[..., "list[list[Any]] | None"]  # read(sheet, r0, c0, r1, c1, display=False)
_PLOTS = {
    "barChart": "bar", "bar3DChart": "bar", "lineChart": "line", "line3DChart": "line", "areaChart": "area",
    "area3DChart": "area", "pieChart": "pie", "pie3DChart": "pie", "doughnutChart": "pie", "scatterChart": "scatter",
    "ofPieChart": "other", "radarChart": "other", "bubbleChart": "other", "stockChart": "other",
    "surfaceChart": "other", "surface3DChart": "other",
}


def _rel_kind(t: str) -> str:
    return t.rsplit("/", 1)[-1]


def _read(model: PackageModel, name: str | None) -> bytes | None:
    if not name or name not in model.by_name or model.zin.by_name[name].file_size > _MAX_PART:
        return None
    return model.read(name)


def _targets(model: PackageModel, part: str, kind: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for rel in model.relationships(part):
        if rel.external or _rel_kind(rel.type) != kind:
            continue
        try:
            actual = model.actual_name(resolve_target(part, rel.target))
        except Exception:  # noqa: BLE001, S112 - an escaping relationship is ignored here (the importer has reported it)
            continue
        if actual:
            out[rel.id] = actual
    return out


def parse_range(ref: str) -> tuple[str, int, int, int, int] | None:
    m = _REF.match(ref.strip())
    if not m:
        return None
    try:
        r0, c0 = parse_ref(f"{m.group(3)}{m.group(4)}")
        r1, c1 = parse_ref(f"{m.group(5)}{m.group(6)}") if m.group(5) else (r0, c0)
    except (ValueError, OverflowError):
        return None
    sheet = (m.group(1) or m.group(2)).replace("''", "'")
    return sheet, min(r0, r1), min(c0, c1), max(r0, r1), max(c0, c1)


# ------------------------------------------------------------------------------------------------ drawings
def _anchors(data: bytes, depth: int, deadline: Any) -> list[dict[str, Any]]:
    """Every chart frame of a drawing: its anchor (in pixels/cells), its name and the relationship id of its chart."""
    out: list[dict[str, Any]] = []
    cur: dict[str, Any] | None = None
    stack: list[str] = []
    text: list[str] = []

    def start(name: str, a: dict[str, str]) -> None:
        nonlocal cur
        n = xmlsafe.local(name)
        stack.append(n)
        text.clear()
        if n in ("twoCellAnchor", "oneCellAnchor", "absoluteAnchor") and len(stack) == 2:
            cur = {"kind": n, "from": {}, "to": {}, "ext": None, "pos": None, "name": None, "rid": None, "chartex": False}
        elif cur is None:
            return
        elif n == "ext" and "cx" in a and cur["kind"] != "twoCellAnchor" and "graphicFrame" not in stack:
            cur["ext"] = (int(a.get("cx", "0") or 0), int(a.get("cy", "0") or 0))
        elif n == "pos" and "x" in a:
            cur["pos"] = (int(a.get("x", "0") or 0), int(a.get("y", "0") or 0))
        elif n == "cNvPr" and "graphicFrame" in stack and cur["name"] is None:
            cur["name"] = a.get("name")
        elif n == "chart" and "id" not in a:
            for k, v in a.items():
                if k.endswith(" id"):
                    cur["rid"] = v
        elif n == "chart":
            cur["rid"] = a.get("id")

    def chars(s: str) -> None:
        text.append(s)

    def end(name: str) -> None:
        nonlocal cur
        n = xmlsafe.local(name)
        if cur is not None and len(stack) >= 3 and stack[-2] in ("from", "to") and stack[-3] in ("twoCellAnchor",):
            try:
                cur[stack[-2]][n] = int("".join(text).strip() or 0)
            except ValueError:
                pass
        elif cur is not None and len(stack) >= 3 and stack[-2] == "from" and stack[-3] == "oneCellAnchor":
            try:
                cur["from"][n] = int("".join(text).strip() or 0)
            except ValueError:
                pass
        text.clear()
        if n in ("twoCellAnchor", "oneCellAnchor", "absoluteAnchor") and len(stack) == 2 and cur is not None:
            if cur["rid"]:
                out.append(cur)
            cur = None
        stack.pop()

    xmlsafe.parse(data, start=start, end=end, chars=chars, max_depth=depth, deadline=deadline)
    return out


def _anchor(a: dict[str, Any]) -> dict[str, Any]:
    f, t = a["from"], a["to"]
    out: dict[str, Any] = {"r0": max(f.get("row", 0), 0), "c0": max(f.get("col", 0), 0),
                           "dx0": f.get("colOff", 0) / EMU_PER_PX, "dy0": f.get("rowOff", 0) / EMU_PER_PX}
    if a["kind"] == "twoCellAnchor":
        out.update(r1=max(t.get("row", 0), 0), c1=max(t.get("col", 0), 0),
                   dx1=t.get("colOff", 0) / EMU_PER_PX, dy1=t.get("rowOff", 0) / EMU_PER_PX)
    elif a["ext"]:
        out.update(w=a["ext"][0] / EMU_PER_PX, h=a["ext"][1] / EMU_PER_PX)
    if a["kind"] == "absoluteAnchor":  # no cell: the position is a distance from the sheet's corner; the app places it
        out.update(r0=0, c0=0, dx0=(a["pos"] or (0, 0))[0] / EMU_PER_PX, dy0=(a["pos"] or (0, 0))[1] / EMU_PER_PX)
    return out


# --------------------------------------------------------------------------------------------------- charts
class _Ser:
    def __init__(self) -> None:
        self.name_ref: str | None = None
        self.name_v: str | None = None
        self.cat_ref: str | None = None
        self.val_ref: str | None = None
        self.x_ref: str | None = None
        self.cache: dict[str, list[tuple[int, str]]] = {}


def _parse_chart(data: bytes, depth: int, deadline: Any) -> dict[str, Any]:
    info: dict[str, Any] = {"plots": [], "title": [], "axis": {}, "series": [], "legend": False, "barDir": "col",
                            "grouping": "standard", "doughnut": False, "axes": 0, "three_d": False}
    stack: list[str] = []
    text: list[str] = []
    ser: _Ser | None = None
    holder: dict[str, Any] = {"kind": "", "pt": -1}
    axis_order: list[str] = []

    def start(name: str, a: dict[str, str]) -> None:
        nonlocal ser
        n = xmlsafe.local(name)
        stack.append(n)
        text.clear()
        if n in _PLOTS or n.endswith("Chart"):
            info["plots"].append(n)
            if n == "doughnutChart":
                info["doughnut"] = True
            if "3D" in n:
                info["three_d"] = True
        elif n == "barDir":
            info["barDir"] = a.get("val", "col")
        elif n == "grouping" and len(info["plots"]) == 1 and "ser" not in stack:
            info["grouping"] = a.get("val", "standard")
        elif n == "legend":
            info["legend"] = True
        elif n in ("catAx", "valAx", "dateAx", "serAx"):
            axis_order.append(n)
        elif n == "ser":
            ser = _Ser()
        elif n == "pt":
            holder["pt"] = int(a.get("idx", "-1") or -1)
        elif n in ("cat", "val", "xVal", "yVal", "tx") and ser is not None:
            holder["kind"] = n
        elif n == "view3D":
            info["three_d"] = True

    def chars(s: str) -> None:
        text.append(s)

    def end(name: str) -> None:
        nonlocal ser
        n = xmlsafe.local(name)
        s = "".join(text)
        if n == "t" and "title" in stack:
            where = "chart" if not any(x in stack for x in ("catAx", "valAx", "dateAx", "serAx")) else (axis_order[-1] if axis_order else "")
            if "ser" in stack:
                pass
            elif where == "chart":
                info["title"].append(s)
            elif where:
                info["axis"].setdefault(len(axis_order) - 1, []).append(s)
        elif ser is not None:
            k = holder["kind"]
            if n == "f":
                if k == "tx":
                    ser.name_ref = s
                elif k == "cat":
                    ser.cat_ref = s
                elif k in ("val", "yVal"):
                    ser.val_ref = s
                elif k == "xVal":
                    ser.x_ref = s
            elif n == "v":
                if k == "tx" and ser.name_v is None:
                    ser.name_v = s
                elif k and holder["pt"] >= 0:
                    ser.cache.setdefault(k, []).append((holder["pt"], s))
            elif n == "ser":
                info["series"].append(ser)
                ser = None
                holder["kind"] = ""
        text.clear()
        stack.pop()

    xmlsafe.parse(data, start=start, end=end, chars=chars, max_depth=depth, deadline=deadline)
    info["axes"] = len(axis_order)
    info["axis_kinds"] = axis_order
    return info


def _num(v: Any) -> float | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    return None


def _values(ref: str | None, cache: list[tuple[int, str]] | None, read: CellReader, *, numeric: bool,
            state: dict[str, bool]) -> list[Any]:
    """The values behind a series range: read from the cells now, else the file's cached copy."""
    rng = parse_range(ref) if ref else None
    if rng is not None and (rng[3] - rng[1] + 1) * (rng[4] - rng[2] + 1) <= _MAX_POINTS:
        rows = read(*rng, display=not numeric)
        if rows is not None:
            flat = [v for row in rows for v in row]
            return [_num(v) for v in flat] if numeric else [v if isinstance(v, (str, int, float)) and not isinstance(v, bool) else None for v in flat]
    if cache:
        state["cached"] = True
        n = max(i for i, _ in cache) + 1
        out: list[Any] = [None] * min(n, _MAX_POINTS)
        for i, s in cache:
            if i < len(out):
                if numeric:
                    try:
                        out[i] = float(s)
                    except ValueError:
                        out[i] = None
                else:
                    out[i] = s
        return out
    return []


def _source(series: list[_Ser], read: CellReader) -> tuple[dict[str, Any] | None, str | None]:
    """The table of the sheet the chart draws, when it is a plain one (category column + value columns, header above)."""
    if not series:
        return None, None
    sheets = set()
    cols: list[tuple[int, int, int, int]] = []  # value range per series
    cat: tuple[int, int, int, int] | None = None
    for s in series:
        v = parse_range(s.val_ref) if s.val_ref else None
        if v is None:
            return None, "no_header"
        sheets.add(v[0])
        if v[2] != v[4]:
            return None, "rows_orientation"
        cols.append(v[1:])
        c = parse_range(s.cat_ref) if s.cat_ref else None
        if c is not None:
            sheets.add(c[0])
            if c[2] != c[4]:
                return None, "rows_orientation"
            if cat is not None and cat != c[1:]:
                return None, "no_header"
            cat = c[1:]
    if len(sheets) != 1:
        return None, "several_sheets"
    r0, r1 = cols[0][0], cols[0][2]
    if any((a, b) != (r0, r1) for a, _, b, _ in cols) or (cat and (cat[0], cat[2]) != (r0, r1)):
        return None, "no_header"
    if r0 < 1:
        return None, "no_header"
    # the header row is the row above the data; every series name must sit in it (or the cell above the values)
    first_cols = [c[1] for c in cols]
    allc = first_cols + ([cat[1]] if cat else [])
    top = r0 - 1
    for s, col in zip(series, first_cols):
        n = parse_range(s.name_ref) if s.name_ref else None
        if n is None or (n[1], n[2]) != (top, col):
            return None, "no_header"
    c0, c1 = min(allc), max(allc)
    return {
        "range": (next(iter(sheets)), top, c0, r1, c1),
        "category_col": (cat[1] - c0) if cat else None,
        "value_cols": [c - c0 for c in first_cols],
    }, None


def _chart(model: PackageModel, part: str, frame: dict[str, Any], sheet_id: str, read: CellReader, id_for: Callable[[str], str | None],
           depth: int, deadline: Any) -> dict[str, Any] | None:
    data = _read(model, part)
    if data is None:
        return None
    warnings: list[str] = []
    out: dict[str, Any] = {"id": part, "sheet_id": sheet_id, "name": frame.get("name"), "anchor": _anchor(frame),
                           "title": None, "type": "other", "horizontal": False, "stack": "none", "donut": False,
                           "legend": False, "axis_titles": {}, "series": [], "source": None, "warnings": warnings}
    if re.search(r"/chartEx\d+\.xml$", part, re.IGNORECASE):
        warnings.append("unsupported_type")
        return out
    try:
        info = _parse_chart(data, depth, deadline)
    except Exception:  # noqa: BLE001 - one unreadable chart must not hide the others
        warnings.append("unsupported_type")
        return out
    plots = info["plots"]
    kinds = []
    for p in plots:
        k = _PLOTS.get(p, "other")
        if k not in kinds:
            kinds.append(k)
    out["type"] = kinds[0] if kinds else "other"
    if len(kinds) > 1:
        warnings.append("combo")
    if out["type"] == "other":
        warnings.append("unsupported_type")
    if info["three_d"]:
        warnings.append("three_d")
    if info["axes"] > 2:
        warnings.append("secondary_axis")
    out["horizontal"] = out["type"] == "bar" and info["barDir"] == "bar"
    g = info["grouping"]
    out["stack"] = "percent" if g == "percentStacked" else "stacked" if g == "stacked" else "none"
    out["donut"] = bool(info["doughnut"])
    out["legend"] = bool(info["legend"])
    out["title"] = "".join(info["title"]).strip() or None
    kinds_ax = info["axis_kinds"]
    for i, parts in info["axis"].items():
        label = "".join(parts).strip()
        if not label:
            continue
        key = "x" if (i == 0) else "y"
        if kinds_ax[i] == "valAx" and out["type"] != "scatter" and i != 0:
            key = "y"
        out["axis_titles"].setdefault(key, label)
    state = {"cached": False}
    for s in info["series"]:
        name = s.name_v
        nrng = parse_range(s.name_ref) if s.name_ref else None
        if nrng is not None:
            rows = read(*nrng)
            if rows and rows[0] and rows[0][0] is not None:
                name = str(rows[0][0])
        scatter = out["type"] == "scatter"
        cat_ref = s.x_ref if scatter else s.cat_ref
        cats = _values(cat_ref, s.cache.get("xVal" if scatter else "cat"), read, numeric=scatter, state=state)
        vals = _values(s.val_ref, s.cache.get("yVal" if scatter else "val"), read, numeric=True, state=state)
        ser: dict[str, Any] = {"name": name, "categories": [] if scatter else cats, "values": vals,
                               "refs": [r for r in (s.val_ref, cat_ref) if r]}
        if scatter:
            ser["x_values"] = cats
        out["series"].append(ser)
    if state["cached"]:
        warnings.append("cached_values")
    if out["type"] in ("bar", "line", "area", "pie") and not info["three_d"] and len(kinds) == 1:
        src, why = _source(info["series"], read)
        if src is not None:
            sheet, r0, c0, r1, c1 = src["range"]
            sid = id_for(sheet)
            if sid is not None:
                out["source"] = {"range": {"sheet_id": sid, "r0": r0, "c0": c0, "r1": r1, "c1": c1},
                                 "category_col": src["category_col"], "value_cols": src["value_cols"]}
        elif why:
            warnings.append(why)
    return out


# ---------------------------------------------------------------------------------------------------- pivots
def _pivot(model: PackageModel, part: str, sheet_id: str, depth: int, deadline: Any) -> dict[str, Any] | None:
    data = _read(model, part)
    if data is None:
        return None
    d: dict[str, Any] = {"name": part.rsplit("/", 1)[-1], "ref": None, "rows": [], "cols": [], "pages": [], "data": [],
                         "fields": 0}
    stack: list[str] = []

    def start(name: str, a: dict[str, str]) -> None:
        n = xmlsafe.local(name)
        stack.append(n)
        if n == "pivotTableDefinition":
            d["name"] = a.get("name", d["name"])
        elif n == "location":
            d["ref"] = a.get("ref")
        elif n == "field" and len(stack) >= 2 and stack[-2] in ("rowFields", "colFields"):
            d["rows" if stack[-2] == "rowFields" else "cols"].append(int(a.get("x", "-1") or -1))
        elif n == "pageField":
            d["pages"].append(int(a.get("fld", "-1") or -1))
        elif n == "dataField":
            d["data"].append((int(a.get("fld", "-1") or -1), a.get("subtotal", "sum"), a.get("name")))

    def end(_name: str) -> None:
        stack.pop()

    try:
        xmlsafe.parse(data, start=start, end=end, max_depth=depth, deadline=deadline)
    except Exception:  # noqa: BLE001
        return None
    cache_part = next(iter(_targets(model, part, "pivotCacheDefinition").values()), None)
    names: list[str] = []
    src: dict[str, str] = {}
    cdata = _read(model, cache_part)
    if cdata is not None:
        def cstart(name: str, a: dict[str, str]) -> None:
            n = xmlsafe.local(name)
            if n == "cacheField":
                names.append(a.get("name", ""))
            elif n == "worksheetSource":
                src.update(a)

        try:
            xmlsafe.parse(cdata, start=cstart, max_depth=depth, deadline=deadline)
        except Exception:  # noqa: BLE001, S110
            pass
    d["names"], d["src"] = names, src
    return d


def _pivot_out(d: dict[str, Any], part: str, sheet_id: str, id_for: Callable[[str], str | None]) -> dict[str, Any] | None:
    ref = d["ref"]
    rng = parse_range(f"S!{ref}") if ref else None
    if rng is None:
        return None
    names: list[str] = d["names"]
    src: dict[str, str] = d["src"]
    def label(i: int) -> str | None:
        return names[i] if 0 <= i < len(names) and names[i] else None

    warnings: list[str] = []
    values_on = "cols"
    rows = [x for i in d["rows"] if (x := label(i))]
    cols = [x for i in d["cols"] if (x := label(i))]
    if -2 in d["rows"]:
        values_on = "rows"
    values = [{"field": label(f) or "", "func": fn, "name": nm} for f, fn, nm in d["data"] if label(f)]
    out = {"id": part, "sheet_id": sheet_id, "name": d["name"],
           "location": {"sheet_id": sheet_id, "r0": rng[1], "c0": rng[2], "r1": rng[3], "c1": rng[4]},
           "source_sheet": src.get("sheet"), "source_ref": src.get("ref"), "source_name": src.get("name"),
           "rows": rows, "cols": cols, "filters": [x for i in d["pages"] if (x := label(i))],
           "values": values, "values_on": values_on, "warnings": warnings}
    if src.get("name") and not src.get("ref"):
        warnings.append("named_source")
    elif not (src.get("sheet") and src.get("ref")) or id_for(src["sheet"]) is None:
        warnings.append("no_source")
    if not values or not (rows or cols):
        warnings.append("no_rows_or_values")
    return out


# ---------------------------------------------------------------------------------------------------- entry
def sheet_objects(model: PackageModel, sheet_part: str, sheet_id: str, read: CellReader,
                  id_for: Callable[[str], str | None]) -> dict[str, Any]:
    """The charts and pivot tables the file has on one sheet (plain dicts that validate as `SheetObjects`)."""
    depth, deadline = model.zin.limits.max_xml_depth, model.zin.deadline
    charts: list[dict[str, Any]] = []
    pivots: list[dict[str, Any]] = []
    if not sheet_part:
        return {"sheet_id": sheet_id, "charts": charts, "pivots": pivots}
    for dpart in _targets(model, sheet_part, "drawing").values():
        data = _read(model, dpart)
        if data is None:
            continue
        try:
            frames = _anchors(data, depth, deadline)
        except Exception:  # noqa: BLE001, S112
            continue
        chart_parts = {**_targets(model, dpart, "chart"), **_targets(model, dpart, "chartEx")}
        for fr in frames:
            cp = chart_parts.get(fr["rid"])
            if cp is None:
                continue
            c = _chart(model, cp, fr, sheet_id, read, id_for, depth, deadline)
            if c is not None:
                charts.append(c)
    for ppart in _targets(model, sheet_part, "pivotTable").values():
        d = _pivot(model, ppart, sheet_id, depth, deadline)
        p = _pivot_out(d, ppart, sheet_id, id_for) if d else None
        if p is not None:
            pivots.append(p)
    return {"sheet_id": sheet_id, "charts": charts, "pivots": pivots}
