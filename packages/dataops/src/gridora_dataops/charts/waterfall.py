"""Waterfall: how a sequence of increases and decreases adds up to a total.

Order is the point, so rows keep their order (or are put in time order for dates). Each step starts where the previous
one ended; a step can be marked as a total (it then shows the running sum at that point) and a final total can be added."""
from __future__ import annotations

import math
from typing import Any

import polars as pl
from gridora_contracts.models import ChartData, ChartSort, ChartSpec

from ..errors import DataOpsError, pointer
from .adapters import series_cols
from .common import Axis, Cat, Notes, aggregate_values, category_values, numbers, time_axis
from .transform import apply_order, order_axis

_CHRONO = ChartSort(by="category", direction="asc")
MAX_STEPS = 100
FINAL_LABEL = "Σ"  # language-neutral name of the final total; the browser shows its own word for it
ADDITIVE = ("sum", "count")


def _cleaner(deltas: list[float]):  # type: ignore[no-untyped-def]
    """Rounds running totals to 12 significant digits of the LARGEST step, so 0.1 + 0.2 - 0.3 is 0, not 5.6e-17."""
    scale = max((abs(d) for d in deltas), default=0.0)
    if scale == 0 or not math.isfinite(scale):
        return lambda x: float(x)
    decimals = 12 - math.floor(math.log10(scale)) - 1
    return lambda x: round(float(x), max(0, min(decimals, 300))) + 0.0


def build_waterfall(spec: ChartSpec, frame: pl.DataFrame) -> ChartData:
    notes = Notes()
    if spec.series_by is not None:
        raise DataOpsError("invalid_param", "a waterfall has no series split", path=pointer("series_by"))
    if spec.limit is not None:
        raise DataOpsError("invalid_param", "Top N would break the order of a waterfall", path=pointer("limit"),
                           hint="add a condition, or group rows with Sum")
    if len(spec.series) > 1:
        notes.add("extra_series_ignored", count=len(spec.series) - 1)
    s = spec.series[0]
    if s.category_col is None:
        raise DataOpsError("invalid_param", "a waterfall needs a column that names the steps", path=pointer("series", 0, "category_col"))
    if s.aggregate is not None and s.aggregate not in ADDITIVE:
        raise DataOpsError("invalid_param", "steps are added up: use Sum or Count of rows, or show each row as it is",
                           path=pointer("series", 0, "aggregate"))
    vcol, ccol = series_cols(spec, frame, 0, s)
    assert ccol is not None
    work, labels_by_iso = time_axis(frame, ccol, spec.time, notes, pointer("series", 0, "category_col"))
    agg = s.aggregate or ("sum" if labels_by_iso is not None else None)  # dates are grouped, so they are added
    if agg is not None:
        grouped = aggregate_values(work, [ccol], agg, vcol, "/series/0")
        cats, deltas = category_values(grouped[ccol]), numbers(grouped["__v"])
    else:
        cats, deltas = category_values(work[ccol]), numbers(work[vcol])
    keep = [i for i, d in enumerate(deltas) if d is not None]
    if len(keep) < len(deltas):
        notes.add("rows_excluded", count=len(deltas) - len(keep), reason="empty_value")
    cats = [cats[i] for i in keep]
    steps_in: list[float] = [float(deltas[i]) for i in keep]  # type: ignore[arg-type]  # None were just dropped
    axis = Axis(cats, "time" if labels_by_iso is not None else "category",
                [labels_by_iso.get(str(c), str(c)) for c in cats] if labels_by_iso is not None else None)

    def reorder(by: ChartSort) -> None:
        nonlocal axis, steps_in
        table: list[list[float | None]] = [list(steps_in)]
        axis, (moved,) = apply_order(axis, table, order_axis(axis, table, by))
        steps_in = [float(x or 0.0) for x in moved]

    if axis.kind == "time":
        reorder(_CHRONO)
    if spec.sort is not None and spec.sort.by != "source":
        if spec.options.totals:
            raise DataOpsError("invalid_param", "totals only make sense in the order of the data", path=pointer("sort"),
                               hint="turn the order off, or remove the totals")
        reorder(spec.sort)
    deltas_f = steps_in
    names = [str(c) if not isinstance(c, float) else f"{c:g}" for c in axis.cats]
    shown = axis.labels or names
    if len(names) + (1 if spec.options.show_total else 0) > MAX_STEPS:
        raise DataOpsError("chart_too_many_categories", f"{len(names)} steps (limit {MAX_STEPS})", path=pointer("series", 0, "category_col"),
                           hint="add a condition, or group the rows with Sum")
    _round = _cleaner(deltas_f)
    marked = set(spec.options.totals)
    steps: list[dict[str, Any]] = []
    running = 0.0
    for name, label, d in zip(names, shown, deltas_f, strict=True):
        if name in marked:
            steps.append({"name": label, "delta": _round(running), "start": 0.0, "end": _round(running), "type": "total"})
            continue
        start, running = running, running + float(d)
        kind = "increase" if d > 0 else "decrease" if d < 0 else "zero"
        steps.append({"name": label, "delta": _round(float(d)), "start": _round(start), "end": _round(running), "type": kind})
    unmatched = len(marked - set(names))
    if unmatched:
        notes.add("totals_unmatched", count=unmatched)
    if spec.options.show_total:
        steps.append({"name": FINAL_LABEL, "delta": _round(running), "start": 0.0, "end": _round(running), "type": "final"})
    cats_out: list[Cat] = [st["name"] for st in steps]
    return ChartData(categories=cats_out, series=[{"name": s.name or vcol, "values": [st["delta"] for st in steps]}],
                     categories_kind="time" if axis.kind == "time" else "category", notes=notes.items,
                     meta={"kind": "waterfall", "steps": steps, "total": _round(running), "final": bool(spec.options.show_total)})

