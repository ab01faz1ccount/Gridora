"""FORECAST.ETS and friends: additive exponential triple smoothing (Holt-Winters, the "AAA" model).

The data is put on an even time grid (duplicate times are combined, gaps are filled), the smoothing constants
alpha/beta/gamma are searched down to a resolution of 0.001, and the fitted level, trend and seasonal pattern
are run forward. Excel's own optimiser is not published, so the numbers agree in kind (same model, same options,
same errors) but are not promised to match Excel digit for digit; the confidence interval is the closed-form one
of the additive model, not a simulation.
"""
from __future__ import annotations

import math
import statistics
from collections.abc import Callable
from itertools import pairwise
from typing import Any

from .. import xlerrors as E
from ..values import Arr, XlRaise, is_matrix
from ..xlerrors import XlError
from .helpers import matrix_rows, num, opt_num
from .registry import fn

MAX_POINTS = 50_000
RESOLUTION = 0.001
_AGG: dict[int, Callable[[list[float]], float]] = {
    1: lambda v: sum(v) / len(v),
    2: lambda v: float(len(v)),
    3: lambda v: float(len(v)),
    4: max,
    5: statistics.median,
    6: min,
    7: sum,
}


class _Series:
    """The values on an even grid: `y` at x0 + i * step."""

    def __init__(self, x0: float, step: float, y: list[float]) -> None:
        self.x0, self.step, self.y = x0, step, y


def _flat(v: Any) -> list[Any]:
    return [c for row in matrix_rows(v) for c in row]


def _prepare(ctx: Any, values: Any, timeline: Any, completion: Any, aggregation: Any) -> _Series:
    comp = int(opt_num(ctx, completion, 1))
    agg = int(opt_num(ctx, aggregation, 1))
    if comp not in (0, 1) or agg not in _AGG:
        raise XlRaise(E.NUM)
    ys, xs = _flat(values), _flat(timeline)
    if len(ys) != len(xs):
        raise XlRaise(E.NA)
    groups: dict[float, list[float]] = {}
    for y, x in zip(ys, xs):
        for z in (y, x):
            if isinstance(z, XlError):
                raise XlRaise(z)
        if isinstance(x, bool) or not isinstance(x, (int, float)):
            raise XlRaise(E.VALUE)
        if y is None:
            continue  # an empty cell is a gap
        if isinstance(y, bool) or not isinstance(y, (int, float)):
            if agg == 3 and isinstance(y, str):
                groups.setdefault(float(x), []).append(1.0)
                continue
            raise XlRaise(E.VALUE)
        groups.setdefault(float(x), []).append(float(y))
    if len(groups) < 3:
        raise XlRaise(E.NUM)
    pts = sorted((x, float(_AGG[agg](v))) for x, v in groups.items())
    diffs = [b[0] - a[0] for a, b in pairwise(pts)]
    step = min(diffs)
    if step <= 0:
        raise XlRaise(E.NUM)
    total = round((pts[-1][0] - pts[0][0]) / step) + 1
    if total > MAX_POINTS:
        raise XlRaise(E.NUM)
    slots: dict[int, float] = {}
    for x, y in pts:
        k = (x - pts[0][0]) / step
        if abs(k - round(k)) > 1e-6:
            raise XlRaise(E.NUM)  # the time steps are not even
        slots[round(k)] = y
    if (total - len(slots)) / total > 0.3:
        raise XlRaise(E.NUM)
    grid = [0.0] * total
    known = sorted(slots)
    for i in range(total):
        if i in slots:
            grid[i] = slots[i]
    if comp == 1:
        for a, b in pairwise(known):
            for i in range(a + 1, b):
                grid[i] = slots[a] + (slots[b] - slots[a]) * (i - a) / (b - a)
    return _Series(pts[0][0], step, grid)


class _Fit:
    def __init__(self, m: int, params: tuple[float, float, float], y: list[float]) -> None:
        self.m, self.params, self.y = m, params, y
        self.level = self.trend = 0.0
        self.season: list[float] = []
        self.fitted: list[float] = []
        self.start = 0
        self.sse = math.inf
        self.run()

    def run(self) -> None:
        y, m = self.y, self.m
        a, b, g = self.params
        n = len(y)
        if m > 1:
            first = sum(y[:m]) / m
            second = sum(y[m : 2 * m]) / m
            lvl, trd = first, (second - first) / m
            seas = [y[i] - first for i in range(m)]
            start = m
        else:
            k = min(n - 1, 3)
            lvl, trd = y[0], (y[k] - y[0]) / k
            seas = []
            start = 1
        fitted = list(y[:start])
        sse = 0.0
        for t in range(start, n):
            so = seas[t - m] if m > 1 else 0.0
            f = lvl + trd + so
            fitted.append(f)
            e = y[t] - f
            sse += e * e
            nl = a * (y[t] - so) + (1 - a) * (lvl + trd)
            trd = b * (nl - lvl) + (1 - b) * trd
            if m > 1:
                seas.append(g * (y[t] - nl) + (1 - g) * so)
            lvl = nl
        self.level, self.trend, self.season = lvl, trd, seas
        self.fitted, self.start, self.sse = fitted, start, sse

    def forecast(self, h: int) -> float:
        n = len(self.y)
        s = self.season[n - self.m + (h - 1) % self.m] if self.m > 1 else 0.0
        return self.level + h * self.trend + s

    @property
    def errors(self) -> list[float]:
        return [self.y[t] - self.fitted[t] for t in range(self.start, len(self.y))]


def _optimise(y: list[float], m: int) -> _Fit:
    dims = 3 if m > 1 else 2

    def mk(p: list[float]) -> _Fit:
        return _Fit(m, (p[0], p[1], p[2] if dims == 3 else 0.0), y)

    n = len(y)
    coarse = [0.0, 0.2, 0.4, 0.6, 0.8, 1.0] if n * m < 20000 else [0.1, 0.5, 0.9]
    best, bp = None, [0.5, 0.5, 0.5]
    for a in coarse:
        for b in coarse:
            for g in coarse if dims == 3 else [0.0]:
                f = mk([a, b, g])
                if best is None or f.sse < best.sse:
                    best, bp = f, [a, b, g]
    assert best is not None
    step = 0.1
    while step >= RESOLUTION / 2:
        moved = True
        while moved:
            moved = False
            for d in range(dims):
                for sign in (1, -1):
                    q = list(bp)
                    q[d] = min(1.0, max(0.0, round(q[d] + sign * step, 6)))
                    if q[d] == bp[d]:
                        continue
                    f = mk(q)
                    if f.sse < best.sse - 1e-12:
                        best, bp, moved = f, q, True
        step /= 2
    q = [round(v, 3) for v in bp]
    return mk(q) if q != bp else best


def _season_length(y: list[float]) -> int:
    n = len(y)
    if n < 6:
        return 1
    xs = list(range(n))
    mx, my = sum(xs) / n, sum(y) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (v - my) for x, v in zip(xs, y)) / sxx
    res = [v - (my + slope * (x - mx)) for x, v in zip(xs, y)]
    var = sum(r * r for r in res)
    if var <= 1e-12:
        return 1
    acf = {k: sum(res[i] * res[i + k] for i in range(n - k)) / var for k in range(2, n // 2 + 1)}
    if not acf:
        return 1
    top = max(acf.values())
    if top < 0.3:
        return 1
    m = min(k for k, v in acf.items() if v >= 0.9 * top)
    plain, seasonal = _optimise(y, 1), _optimise(y, m)
    plain_mse = plain.sse / max(1, n - plain.start)
    seas_mse = seasonal.sse / max(1, n - seasonal.start)
    return m if seas_mse < plain_mse else 1


def _period(ctx: Any, ser: _Series, seasonality: Any) -> int:
    s = int(opt_num(ctx, seasonality, 1))
    if s < 0 or s > 8760:
        raise XlRaise(E.NUM)
    if s == 1:
        return _season_length(ser.y)
    if s == 0:
        return 1
    if len(ser.y) < 2 * s:
        raise XlRaise(E.NUM)
    return s


def _model(ctx: Any, ser: _Series, seasonality: Any) -> _Fit:
    m = _period(ctx, ser, seasonality)
    if m > 1 and len(ser.y) < 2 * m:
        m = 1
    return _optimise(ser.y, m)


def _at(fit: _Fit, ser: _Series, x: float) -> float:
    t = (x - ser.x0) / ser.step
    n = len(ser.y)
    if t < -1e-9:
        raise XlRaise(E.NUM)
    if t <= n - 1 + 1e-9:
        i = min(math.floor(t + 1e-9), n - 1)
        frac = t - i
        if frac < 1e-9 or i == n - 1:
            return fit.fitted[i]
        return fit.fitted[i] + (fit.fitted[i + 1] - fit.fitted[i]) * frac
    h = t - (n - 1)
    lo = math.floor(h + 1e-9)
    frac = h - lo
    if frac < 1e-9:
        return fit.forecast(lo)
    base = fit.forecast(lo) if lo >= 1 else fit.fitted[n - 1]
    return base + (fit.forecast(lo + 1) - base) * frac


@fn("FORECAST.ETS", 3, 6, arr=True)
def f_forecast_ets(ctx: Any, target: Any, values: Any, timeline: Any, seasonality: Any = None,
                   completion: Any = None, aggregation: Any = None) -> Any:
    ser = _prepare(ctx, values, timeline, completion, aggregation)
    fit = _model(ctx, ser, seasonality)
    if is_matrix(target):
        rows: list[list[Any]] = []
        for row in matrix_rows(target):
            out: list[Any] = []
            for x in row:
                if isinstance(x, XlError):
                    out.append(x)
                    continue
                try:
                    if isinstance(x, bool) or not isinstance(x, (int, float)):
                        raise XlRaise(E.VALUE)
                    out.append(_at(fit, ser, float(x)))
                except XlRaise as e:
                    out.append(e.err)
            rows.append(out)
        return Arr(rows)
    return _at(fit, ser, num(ctx, target))


@fn("FORECAST.ETS.CONFINT", 3, 7, arr=True)
def f_forecast_ets_confint(ctx: Any, target: Any, values: Any, timeline: Any, confidence: Any = None,
                           seasonality: Any = None, completion: Any = None, aggregation: Any = None) -> float:
    level = opt_num(ctx, confidence, 0.95)
    if not 0 < level < 1:
        raise XlRaise(E.NUM)
    ser = _prepare(ctx, values, timeline, completion, aggregation)
    fit = _model(ctx, ser, seasonality)
    n = len(ser.y)
    t = (num(ctx, target) - ser.x0) / ser.step
    if t < -1e-9:
        raise XlRaise(E.NUM)
    h = max(1, math.ceil(t - (n - 1) - 1e-9))
    a, b, g = fit.params
    be, ge = a * b, g * (1 - a)  # the same model in its error-correction form
    used = 2 + (fit.m + 1 if fit.m > 1 else 0)
    sigma2 = fit.sse / max(1, (n - fit.start) - used)
    acc = 1.0
    for j in range(1, h):
        c = a + j * be + (ge if fit.m > 1 and j % fit.m == 0 else 0.0)
        acc += c * c
    z = statistics.NormalDist().inv_cdf(0.5 + level / 2)
    return z * math.sqrt(sigma2 * acc)


@fn("FORECAST.ETS.SEASONALITY", 2, 4, arr=True)
def f_forecast_ets_seasonality(ctx: Any, values: Any, timeline: Any, completion: Any = None,
                               aggregation: Any = None) -> float:
    ser = _prepare(ctx, values, timeline, completion, aggregation)
    return float(_season_length(ser.y))


@fn("FORECAST.ETS.STAT", 3, 6, arr=True)
def f_forecast_ets_stat(ctx: Any, values: Any, timeline: Any, kind: Any, seasonality: Any = None,
                        completion: Any = None, aggregation: Any = None) -> float:
    k = round(num(ctx, kind))
    if not 1 <= k <= 9:
        raise XlRaise(E.NUM)
    ser = _prepare(ctx, values, timeline, completion, aggregation)
    fit = _model(ctx, ser, seasonality)
    a, b, g = fit.params
    if k == 1:
        return a
    if k == 2:
        return b
    if k == 3:
        return g
    if k == 8:
        return ser.step
    if k == 9:
        return float(fit.m)
    err = fit.errors
    cnt = max(1, len(err))
    mae = sum(abs(e) for e in err) / cnt
    if k == 6:
        return mae
    if k == 7:
        return math.sqrt(sum(e * e for e in err) / cnt)
    ys, st = fit.y, fit.start
    if k == 5:
        terms = []
        for t in range(st, len(ys)):
            d = abs(ys[t]) + abs(fit.fitted[t])
            if d:
                terms.append(2 * abs(ys[t] - fit.fitted[t]) / d)
        return sum(terms) / max(1, len(terms))
    lag = max(1, fit.m)  # k == 4: the error next to that of repeating the last period
    naive = sum(abs(ys[t] - ys[t - lag]) for t in range(st, len(ys))) / cnt
    if naive == 0:
        raise XlRaise(E.DIV0)
    return mae / naive
