"""Multiple regression (LINEST, LOGEST) and F.TEST."""
from __future__ import annotations

import math
from typing import Any

from .. import xlerrors as E
from ..values import Arr, Scalar, XlRaise
from ..xlerrors import XlError
from .helpers import boolean, matrix_rows, scalar
from .registry import REGISTRY, fn


def _numeric_rows(a: Any) -> list[list[float]]:
    rows = matrix_rows(a)
    out: list[list[float]] = []
    for r in rows:
        row = []
        for v in r:
            if isinstance(v, XlError):
                raise XlRaise(v)
            if isinstance(v, bool) or not isinstance(v, (int, float)):
                raise XlRaise(E.VALUE)
            row.append(float(v))
        out.append(row)
    return out


def _solve_inverse(a: list[list[float]]) -> list[list[float]]:
    """Inverse by Gauss-Jordan with partial pivoting; singular (collinear data) -> #NUM!."""
    n = len(a)
    m = [row[:] + [1.0 if i == j else 0.0 for j in range(n)] for i, row in enumerate(a)]
    scale = max((abs(v) for row in a for v in row), default=1.0) or 1.0
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(m[r][col]))
        if abs(m[piv][col]) <= 1e-12 * scale:
            raise XlRaise(E.NUM)
        m[col], m[piv] = m[piv], m[col]
        p = m[col][col]
        m[col] = [v / p for v in m[col]]
        for r in range(n):
            if r != col and m[r][col] != 0.0:
                f = m[r][col]
                m[r] = [v - f * w for v, w in zip(m[r], m[col], strict=True)]
    return [row[n:] for row in m]


def _design(ys: Any, xs: Any) -> tuple[list[float], list[list[float]]]:
    yr = _numeric_rows(ys)
    y_is_row = len(yr) == 1 and len(yr[0]) > 1
    y = yr[0] if y_is_row else [v for r in yr for v in r]
    n = len(y)
    if xs is None:
        return y, [[float(i + 1)] for i in range(n)]
    xr = _numeric_rows(xs)
    if y_is_row:  # y is a row: every row of x is one variable
        if len(xr[0]) != n:
            raise XlRaise(E.NA)
        return y, [[xr[v][i] for v in range(len(xr))] for i in range(n)]
    if len(xr) != n:
        raise XlRaise(E.NA)
    return y, xr


def _fit(y: list[float], x: list[list[float]], const: bool, stats: bool, *, log: bool) -> Arr:
    n, k = len(y), len(x[0])
    if n == 0 or k == 0:
        raise XlRaise(E.VALUE)
    if log and any(v <= 0 for v in y):
        raise XlRaise(E.NUM)
    t = [math.log(v) for v in y] if log else y
    cols = [r[:] + ([1.0] if const else []) for r in x]  # intercept is the last column, like Excel's output
    p = k + (1 if const else 0)
    if n < p:
        raise XlRaise(E.NUM)
    xtx = [[math.fsum(row[i] * row[j] for row in cols) for j in range(p)] for i in range(p)]
    inv = _solve_inverse(xtx)
    xty = [math.fsum(row[i] * v for row, v in zip(cols, t, strict=True)) for i in range(p)]
    beta = [math.fsum(inv[i][j] * xty[j] for j in range(p)) for i in range(p)]
    fitted = [math.fsum(b * v for b, v in zip(beta, row, strict=True)) for row in cols]
    ss_res = math.fsum((a - f) ** 2 for a, f in zip(t, fitted, strict=True))
    mean = math.fsum(t) / n
    ss_tot = math.fsum((a - mean) ** 2 for a in t) if const else math.fsum(a * a for a in t)
    ss_reg = ss_tot - ss_res
    order = list(range(k - 1, -1, -1)) + ([k] if const else [])  # last variable first, intercept last
    coef = [beta[i] for i in order]
    shown = [math.exp(c) for c in coef] if log else coef
    if const is False:
        shown = shown + [math.exp(0.0) if log else 0.0]
    width = k + 1
    rows: list[list[Scalar]] = [list(shown)]
    if not stats:
        return Arr(rows)
    df = n - p
    na = E.NA
    if df <= 0:
        raise XlRaise(E.NUM)
    s2 = ss_res / df
    se = [math.sqrt(max(inv[i][i], 0.0) * s2) for i in order]
    if not const:
        se = se + [na]  # type: ignore[list-item]
    r2 = ss_reg / ss_tot if ss_tot else 1.0
    se_y = math.sqrt(s2)
    f_stat = (ss_reg / k) / s2 if s2 > 0 else E.NUM
    pad: list[Scalar] = [na] * (width - 2)
    rows.append(list(se))
    rows.append([r2, se_y, *pad])
    rows.append([f_stat, float(df), *pad])
    rows.append([ss_reg, ss_res, *pad])
    return Arr(rows)


@fn("LINEST", 1, 4, arr=True)
def f_linest(ctx: Any, ys: Any, xs: Any = None, const: Any = None, stats: Any = None) -> Arr:
    y, x = _design(ys, xs)
    use_const = True if const is None or scalar(ctx, const) is None else boolean(ctx, scalar(ctx, const))
    show = False if stats is None or scalar(ctx, stats) is None else boolean(ctx, scalar(ctx, stats))
    return _fit(y, x, use_const, show, log=False)


@fn("LOGEST", 1, 4, arr=True)
def f_logest(ctx: Any, ys: Any, xs: Any = None, const: Any = None, stats: Any = None) -> Arr:
    y, x = _design(ys, xs)
    use_const = True if const is None or scalar(ctx, const) is None else boolean(ctx, scalar(ctx, const))
    show = False if stats is None or scalar(ctx, stats) is None else boolean(ctx, scalar(ctx, stats))
    return _fit(y, x, use_const, show, log=True)


@fn("F.TEST", 2, 2)
def f_ftest(ctx: Any, a: Any, b: Any) -> float:
    def sample(v: Any) -> list[float]:
        out = []
        for r in matrix_rows(v):
            for x in r:
                if isinstance(x, XlError):
                    raise XlRaise(x)
                if isinstance(x, (int, float)) and not isinstance(x, bool):
                    out.append(float(x))
        return out

    x, y = sample(a), sample(b)
    if len(x) < 2 or len(y) < 2:
        raise XlRaise(E.DIV0)

    def var(v: list[float]) -> float:
        m = math.fsum(v) / len(v)
        return math.fsum((i - m) ** 2 for i in v) / (len(v) - 1)

    v1, v2 = var(x), var(y)
    if v1 == 0 or v2 == 0:
        raise XlRaise(E.DIV0)
    d1, d2 = len(x) - 1, len(y) - 1
    f = v1 / v2
    cdf = float(REGISTRY["F.DIST"].fn(ctx, f, d1, d2, True))
    p = 2.0 * min(cdf, 1.0 - cdf)
    return float(min(p, 1.0))
