"""Column facts and chart suggestions for the Chart Builder.

Cheap and deterministic on purpose: a few counts, min/max, a regex look at text that may be dates, and a handful of
name hints. It never decides for the person (every role stays changeable) and never calls anything smarter."""
from __future__ import annotations

import re
from typing import Literal, Optional

import polars as pl
from gridora_contracts.models import (
    ChartColumnProfile,
    ChartLimit,
    ChartProfile,
    ChartSeries,
    ChartSuggestion,
    ChartTime,
)

from ..persian.chars import variant_fold

MAX_SUGGESTIONS = 5
MAX_WATERFALL_SUGGESTED = 40
MAX_PIE_PARTS = 8
MAX_TREEMAP_PARTS = 60
MAX_SERIES_SUGGESTED_COLUMNS = 30
MAX_SERIES_SUGGESTED = 3
MANY_CATEGORIES = 150  # a name per row (a list of people) must show everyone; only a really long list is cut
MAX_BOX_GROUPS_SUGGESTED = 12
BOX_MIN_PER_GROUP = 5  # a box plot of fewer values than this per group says little
SAMPLE = 500
_DATE_TEXT = re.compile(r"^(\d{3,4})[/\-.](\d{1,2})[/\-.](\d{1,2})$")
_ID_NAME = re.compile(r"(^|[\s_\-.])(id|code|no|number|uuid)($|[\s_\-.])|شناسه|کد|شماره", re.IGNORECASE)
_AVG_NAME = re.compile(r"age|rate|ratio|price|score|avg|average|mean|percent|pct|سن|نرخ|قیمت|نمره|درصد|میانگین|امتیاز", re.IGNORECASE)


def _date_text_calendar(s: pl.Series) -> Optional[Literal["gregorian", "jalali"]]:
    """'jalali' / 'gregorian' when (almost) every non-empty text value looks like y/m/d, else None."""
    vals = [v.strip() for v in s.drop_nulls().head(SAMPLE * 4).to_list() if v.strip()][:SAMPLE]
    if not vals:
        return None
    folded = pl.Series("v", vals).to_frame().select(variant_fold(pl.col("v")))["v"].to_list()  # any digit script
    counts = {"jalali": 0, "gregorian": 0}
    for v in folded:
        m = _DATE_TEXT.match(v)
        if not m:
            continue
        y, mo, d = (int(g) for g in m.groups())
        if not (1 <= mo <= 12 and 1 <= d <= 31):
            continue
        if 1200 <= y <= 1600:
            counts["jalali"] += 1
        elif 1700 <= y <= 2200:
            counts["gregorian"] += 1
    best: Literal["gregorian", "jalali"] = "jalali" if counts["jalali"] >= counts["gregorian"] else "gregorian"
    return best if counts[best] >= 0.9 * len(vals) else None


def _column(index: int, name: str, s: pl.Series) -> ChartColumnProfile:
    dtype = s.dtype
    blanks = int((s.str.strip_chars() == "").sum() or 0) if dtype == pl.String else 0
    nulls = s.null_count() + blanks
    rows = len(s)
    kind = ("bool" if dtype == pl.Boolean else "number" if dtype.is_numeric() else
            "date" if dtype == pl.Date or isinstance(dtype, pl.Datetime) else "text")
    if nulls == rows:
        kind = "empty"
    live = s.drop_nulls()
    if dtype == pl.String:
        live = live.filter(live.str.strip_chars() != "")
    prof = ChartColumnProfile(index=index, name=name, kind=kind, nulls=nulls, distinct=live.n_unique() if len(live) else 0)
    if kind == "number":
        finite = live.filter(live.is_finite()) if dtype.is_float() else live
        if len(finite):
            prof.min, prof.max, prof.mean = float(finite.min()), float(finite.max()), float(finite.mean())  # type: ignore[arg-type]
    elif kind == "date" and len(live):
        prof.min, prof.max = live.min().isoformat(), live.max().isoformat()  # type: ignore[union-attr]
    elif kind == "text":
        prof.date_text = _date_text_calendar(live)
    prof.looks_like = _role(prof, live)
    prof.stat_type = _stat_type(prof, live, rows)
    if prof.looks_like == "measure":
        prof.default_aggregate = "avg" if _AVG_NAME.search(name) else "sum"
    elif prof.looks_like == "identifier":
        prof.default_aggregate = "count"
    return prof


StatType = Literal["nominal", "ordinal", "discrete", "continuous", "temporal", "identifier", "boolean"]
Role = Optional[Literal["category", "measure", "time", "identifier"]]


def _role(p: ChartColumnProfile, live: pl.Series) -> Role:
    if p.kind == "empty":
        return None
    if p.kind == "date" or p.date_text:
        return "time"
    if p.kind == "bool":
        return "category"
    if p.kind == "number":
        whole = bool(len(live)) and (live.dtype.is_integer() or bool((live.cast(pl.Float64) % 1 == 0).all()))
        # a plain row counter (1, 2, 3, ...) is an identifier; other unique whole numbers may well be measures
        counter = whole and len(live) >= 3 and p.distinct == len(live) and float(live.max()) - float(live.min()) == len(live) - 1  # type: ignore[arg-type]
        return "identifier" if _ID_NAME.search(p.name) or counter else "measure"
    n = len(live)
    return "identifier" if p.distinct > 200 and p.distinct >= 0.9 * n else "category"


_ORDINAL_SCALES = [
    {"low", "medium", "high"}, {"small", "medium", "large"}, {"poor", "fair", "good", "excellent"},
    {"never", "rarely", "sometimes", "often", "always"}, {"disagree", "neutral", "agree"},
    {"کم", "متوسط", "زیاد"}, {"ضعیف", "متوسط", "خوب", "عالی"}, {"خیلی کم", "کم", "متوسط", "زیاد", "خیلی زیاد"},
    {"a", "b", "c", "d", "f"}, {"1st", "2nd", "3rd"}, {"jan", "feb", "mar"},
]
DISCRETE_MAX_DISTINCT = 20


def _stat_type(p: ChartColumnProfile, live: pl.Series, rows: int) -> Optional[StatType]:
    """What the values are, statistically. A hint: the person can change it, and nothing breaks if it is wrong."""
    if p.kind == "empty":
        return None
    if p.kind == "bool":
        return "boolean"
    if p.kind == "date" or p.date_text:
        return "temporal"
    if p.looks_like == "identifier" and p.kind in ("text", "number"):
        return "identifier"
    if p.kind == "number":
        whole = bool(len(live)) and (live.dtype.is_integer() or bool((live.cast(pl.Float64) % 1 == 0).all()))
        few = p.distinct <= DISCRETE_MAX_DISTINCT or (rows > 0 and p.distinct <= max(DISCRETE_MAX_DISTINCT, 0.02 * rows) and p.distinct <= 50)
        return "discrete" if whole and few else "continuous"
    seen = {v.strip().lower() for v in live.unique().head(60).to_list()}
    if seen and any(len(seen & scale) >= max(2, len(scale) - 1) for scale in _ORDINAL_SCALES):
        return "ordinal"
    return "nominal"


def _suggestions(cols: list[ChartColumnProfile], rows: int) -> list[ChartSuggestion]:
    times = [c for c in cols if c.looks_like == "time"]
    cats = [c for c in cols if c.looks_like == "category"]
    if not cats:  # a column of mostly-unique names (people, products) is still a perfectly good axis
        cats = [c for c in cols if c.looks_like == "identifier" and c.kind == "text"]
    meas = [c for c in cols if c.looks_like == "measure"]
    out: list[ChartSuggestion] = []

    def series(by: ChartColumnProfile) -> list[ChartSeries]:
        # one label per row: show each row as it is, never silently average or add rows together
        raw = rows > 0 and by.distinct >= 0.9 * rows
        return [ChartSeries(name=m.name, value_col=m.index, category_col=by.index,
                            aggregate=None if raw else (m.default_aggregate or "sum"))
                for m in meas[:MAX_SERIES_SUGGESTED]]

    if times and meas:
        t = times[0]
        cal = "jalali" if t.date_text == "jalali" else "gregorian"
        out.append(ChartSuggestion(type="line", series=series(t), reason="time_and_number",
                                   time=ChartTime(calendar=cal, granularity="month" if t.distinct > 60 else None)))
    if cats and meas:
        c = cats[0]
        limit = ChartLimit(top_n=50) if c.distinct > MANY_CATEGORIES else None
        out.append(ChartSuggestion(type="bar", series=series(c), reason="category_and_number", limit=limit))
        first = meas[0]
        positive = first.min is not None and float(first.min) >= 0
        if 2 <= c.distinct <= 8 and positive:
            out.append(ChartSuggestion(type="pie", reason="share_of_total", series=series(c)[:1]))
        elif MAX_PIE_PARTS < c.distinct <= MAX_TREEMAP_PARTS and positive:  # too many parts for a pie
            out.append(ChartSuggestion(type="treemap", reason="parts_of_whole", series=series(c)[:1],
                                       limit=ChartLimit(top_n=30, other=True) if c.distinct > 30 and first.default_aggregate in (None, "sum") else None))
        if len(cats) >= 2 and 2 <= cats[1].distinct <= MAX_SERIES_SUGGESTED_COLUMNS and c.distinct <= MAX_TREEMAP_PARTS:
            out.append(ChartSuggestion(type="heatmap", reason="two_categories_and_number", series=series(c)[:1], series_by=cats[1].index))
    if len(meas) >= 2:
        x, y = meas[0], meas[1]
        out.append(ChartSuggestion(type="scatter", reason="two_numbers",
                                   series=[ChartSeries(name=y.name, value_col=y.index, category_col=x.index)]))
    if cats and meas and meas[0].min is not None and meas[0].max is not None and float(meas[0].min) < 0 < float(meas[0].max):
        c, m = cats[0], meas[0]  # gains and losses with one row per step: how do they add up?
        if c.distinct == rows and 3 <= rows <= MAX_WATERFALL_SUGGESTED:
            out.append(ChartSuggestion(type="waterfall", reason="changes_to_total",
                                       series=[ChartSeries(name=m.name, value_col=m.index, category_col=c.index)]))
    if meas:  # one number: how are its values spread?
        m = meas[0]
        out.append(ChartSuggestion(type="histogram", reason="one_number", series=[ChartSeries(name=m.name, value_col=m.index)]))
    if cats and meas and rows >= BOX_MIN_PER_GROUP * max(2, cats[0].distinct) and 2 <= cats[0].distinct <= MAX_BOX_GROUPS_SUGGESTED:
        out.append(ChartSuggestion(type="boxplot", reason="distribution_by_category",
                                   series=[ChartSeries(name=meas[0].name, value_col=meas[0].index, category_col=cats[0].index)]))
    return out[:MAX_SUGGESTIONS]


def profile_frame(frame: pl.DataFrame) -> ChartProfile:
    cols = [_column(i, name, frame[name]) for i, name in enumerate(frame.columns)]
    return ChartProfile(rows=frame.height, columns=cols, suggestions=_suggestions(cols, frame.height))


__all__ = ["profile_frame"]
