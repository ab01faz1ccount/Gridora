"""Heatmap (two categories, one measure) and treemap (part-of-whole boxes, one or two levels).

Both combine rows with an aggregate (sum unless told otherwise), keep their own validation, and send what they need to
draw in `ChartData.meta` (`kind` says which). Large category counts are refused with a way out, or cut with Top N."""
from __future__ import annotations

from typing import Any, Optional

import polars as pl
from gridora_contracts.models import ChartData, ChartSpec

from ..errors import DataOpsError, pointer
from .adapters import arrange, arrange_series, grouped, series_cols, too_many
from .common import (
    OTHER_CATEGORY,
    Axis,
    Notes,
    aggregate_values,
    category_values,
    numbers,
    resolve,
)
from .transform import apply_limit, apply_order, order_axis

MAX_HEATMAP_ROWS = 200
MAX_TREE_NODES = 500
ADDITIVE = ("sum", "count")


def _single(spec: ChartSpec, notes: Notes) -> ChartSpec:
    """The chart's one series with its aggregate defaulted to sum; extra series are ignored with a note."""
    if len(spec.series) > 1:
        notes.add("extra_series_ignored", count=len(spec.series) - 1)
    s = spec.series[0]
    first = s.model_copy(update={"aggregate": s.aggregate or "sum"})
    return spec.model_copy(update={"series": [first]})


# -------------------------------------------------------------------------------- heatmap
def build_heatmap(spec: ChartSpec, frame: pl.DataFrame) -> ChartData:
    notes = Notes()
    if spec.series_by is None:
        raise DataOpsError("invalid_param", "a heatmap needs a column for its columns", path=pointer("series_by"),
                           hint="choose the second category column")
    if spec.series[0].category_col is None:
        raise DataOpsError("invalid_param", "a heatmap needs a column for its rows", path=pointer("series", 0, "category_col"))
    spec = _single(spec, notes)
    axis, names, values, additive = grouped(spec, frame, notes)
    axis, values = arrange(spec, axis, values, notes, additive=additive)
    names, values = arrange_series(spec, names, values, len(axis.cats), notes, additive=additive)
    if len(axis.cats) > MAX_HEATMAP_ROWS:
        raise DataOpsError("chart_too_many_categories", f"{len(axis.cats)} rows (limit {MAX_HEATMAP_ROWS})",
                           path=pointer("series", 0, "category_col"), hint="show only the biggest rows, or add a condition")
    rows = len(axis.cats)
    cells = [[values[c][r] for c in range(len(names))] for r in range(rows)]
    present = [v for row in cells for v in row if v is not None]
    meta: dict[str, Any] = {
        "kind": "heatmap", "rows": axis.labels or [str(c) for c in axis.cats], "columns": names, "cells": cells,
        "min": min(present) if present else None, "max": max(present) if present else None,
        "aggregate": spec.series[0].aggregate, "empty_cells": rows * len(names) - len(present),
    }
    return ChartData(categories=axis.cats, series=[{"name": n, "values": v} for n, v in zip(names, values, strict=True)],
                     categories_kind=axis.kind, labels=axis.labels, notes=notes.items, meta=meta)


# -------------------------------------------------------------------------------- treemap
def build_treemap(spec: ChartSpec, frame: pl.DataFrame) -> ChartData:
    """Area = value. One level (`category_col`) or two (`series_by` inside each box). Needs positive values."""
    notes = Notes()
    if spec.series[0].category_col is None:
        raise DataOpsError("invalid_param", "a treemap needs a category column", path=pointer("series", 0, "category_col"))
    spec = _single(spec, notes)
    s = spec.series[0]
    vcol, ccol = series_cols(spec, frame, 0, s)
    assert ccol is not None and s.aggregate is not None
    gcol = resolve(frame, spec.series_by, pointer("series_by")) if spec.series_by is not None else None
    if gcol is not None and s.aggregate not in ADDITIVE:
        raise DataOpsError("invalid_param", "a two-level treemap adds up its parts: use Sum or Count of rows",
                           path=pointer("series", 0, "aggregate"), hint="averages of parts cannot make a whole")
    by = [ccol] if gcol is None else [ccol, gcol]
    agg = aggregate_values(frame, by, s.aggregate, vcol, "/series/0")
    parents = category_values(agg[ccol])
    kids = category_values(agg[gcol]) if gcol else [None] * len(parents)
    vals = numbers(agg["__v"])
    empty = sum(1 for v in vals if v is None)
    neg = sum(1 for v in vals if v is not None and v < 0)
    zero = sum(1 for v in vals if v == 0)
    for code, n in (("empty_values", empty), ("negative_values", neg), ("zero_values", zero)):
        if n:
            notes.add(code, count=n)
    tree: dict[str, dict[str, float]] = {}
    for p, k, v in zip(parents, kids, vals, strict=True):
        if v is None or v <= 0:
            continue
        label = str(p) if not isinstance(p, float) else f"{p:g}"
        tree.setdefault(label, {})
        child = "" if k is None else (str(k) if not isinstance(k, float) else f"{k:g}")
        tree[label][child] = tree[label].get(child, 0.0) + v
    if not tree:
        raise DataOpsError("invalid_param", "a treemap needs at least one positive value", path=pointer("series", 0, "value_col"),
                           hint="check the value column, or use a bar chart for values that can be negative")
    names = list(tree)
    totals: list[Optional[float]] = [sum(tree[n].values()) for n in names]
    axis, (totals_v,) = Axis(list(names)), [totals]
    additive = s.aggregate in ADDITIVE
    if spec.limit is not None:
        axis, [totals_v] = apply_limit(axis, [totals_v], spec.limit, additive, notes, keep_order=False)
    # biggest first unless the person asked for another order; "Other" always last
    sort = spec.sort
    order = order_axis(axis, [totals_v], sort) if sort is not None else sorted(
        range(len(axis.cats)), key=lambda i: -(totals_v[i] or 0.0))
    if spec.limit is not None and spec.limit.other and OTHER_CATEGORY in axis.cats:
        at = axis.cats.index(OTHER_CATEGORY)
        order = [i for i in order if i != at] + [at]
    axis, [totals_v] = apply_order(axis, [totals_v], order)
    nodes: list[dict[str, Any]] = []
    leaves = 0
    for name, total in zip(axis.cats, totals_v, strict=True):
        if name == OTHER_CATEGORY and name not in tree:  # the merged remainder has no children of its own
            kept = {n: v for n, v in tree.items() if n not in {str(c) for c in axis.cats}}
            children = {"": sum(sum(c.values()) for c in kept.values())} if gcol is None else _merge(kept)
        else:
            children = tree[str(name)]
        kids_list = _children(children, spec, notes, additive) if gcol is not None else []
        leaves += max(1, len(kids_list))
        nodes.append({"name": str(name), "value": total, "children": kids_list})
    if leaves > MAX_TREE_NODES:
        raise too_many(leaves, pointer("series", 0, "category_col"), MAX_TREE_NODES)
    grand = sum(float(n["value"] or 0) for n in nodes)
    return ChartData(categories=[n["name"] for n in nodes], series=[{"name": s.name or vcol, "values": [n["value"] for n in nodes]}],
                     categories_kind="category", notes=notes.items,
                     meta={"kind": "treemap", "total": grand, "aggregate": s.aggregate, "levels": 2 if gcol else 1, "nodes": nodes})


def _merge(groups: dict[str, dict[str, float]]) -> dict[str, float]:
    out: dict[str, float] = {}
    for kids in groups.values():
        for k, v in kids.items():
            out[k] = out.get(k, 0.0) + v
    return out


def _children(children: dict[str, float], spec: ChartSpec, notes: Notes, additive: bool) -> list[dict[str, Any]]:
    """The boxes inside one parent, biggest first; `series_limit` keeps the top N and can add up the rest."""
    items = sorted(children.items(), key=lambda kv: -kv[1])
    lim = spec.series_limit
    if lim is not None and len(items) > lim.top_n:
        if lim.other and not additive:
            raise DataOpsError("invalid_param", "\"Other\" can only add up sums and counts", path=pointer("series_limit", "other"))
        kept = items[: lim.top_n] if lim.end == "top" else items[-lim.top_n:]
        rest = [kv for kv in items if kv not in kept]
        notes.add("categories_limited", shown=len(kept), total=len(items), axis="children")
        items = kept
        if lim.other and rest:
            items.append((OTHER_CATEGORY, sum(v for _, v in rest)))
            notes.add("other_merged", count=len(rest), axis="children")
    return [{"name": k, "value": v} for k, v in items]
