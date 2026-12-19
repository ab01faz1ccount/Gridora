"""Complex numbers written as text ("3+4i") and Bessel functions."""
from __future__ import annotations

import cmath
import math
import re
from typing import Any

from .. import xlerrors as E
from ..values import XlRaise, to_str
from ..xlerrors import XlError
from .helpers import integer, num, scalar
from .registry import fn

_PART = r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?"
_RE = re.compile(rf"^\s*(?P<re>{_PART})?\s*(?:(?P<sign>[+-])\s*(?P<im>(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)?(?P<suf>[ij]))?\s*$"
                 rf"|^\s*(?P<only>{_PART})?\s*(?P<osuf>[ij])\s*$")


def parse_complex(s: str) -> tuple[complex, str]:
    """Text like 3+4i, -2j, i, 5 -> (value, suffix). Anything else is #NUM!."""
    t = s.replace(" ", "")
    if t == "":
        raise XlRaise(E.NUM)
    m = re.fullmatch(rf"(?P<r>{_PART})?(?:(?P<s>[+-])(?P<i>(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)?(?P<x>[ij]))?", t)
    if m and m.group("x"):
        if m.group("r") is None and m.group("s") is None:
            raise XlRaise(E.NUM)
        im = float((m.group("s") or "+") + (m.group("i") or "1"))
        return complex(float(m.group("r") or 0.0), im), m.group("x")
    m = re.fullmatch(rf"(?P<i>{_PART})?(?P<x>[ij])", t)  # pure imaginary: 4i, -i, i
    if m:
        body = m.group("i")
        im = 1.0 if body is None else (-1.0 if body == "-" else float(body))
        return complex(0.0, im), m.group("x")
    m = re.fullmatch(_PART, t)
    if m:
        return complex(float(t), 0.0), "i"
    if t in ("-i", "+i", "-j", "+j"):
        return complex(0.0, -1.0 if t[0] == "-" else 1.0), t[1]
    raise XlRaise(E.NUM)


def _get(ctx: Any, v: Any) -> tuple[complex, str]:
    s = scalar(ctx, v)
    if isinstance(s, XlError):
        raise XlRaise(s)
    if isinstance(s, bool):
        raise XlRaise(E.VALUE)
    if isinstance(s, (int, float)):
        return complex(float(s), 0.0), "i"
    return parse_complex(to_str(s))


def _g(x: float) -> str:
    if abs(x) < 1e-15:
        return "0"
    out = f"{x:.15g}"
    return out.replace("e+", "E+").replace("e-", "E-")


def fmt(z: complex, suffix: str = "i") -> str:
    if math.isnan(z.real) or math.isnan(z.imag) or math.isinf(z.real) or math.isinf(z.imag):
        raise XlRaise(E.NUM)
    r, i = _g(z.real), _g(z.imag)
    if i == "0":
        return r
    imag = ("" if i in ("1",) else "-" if i == "-1" else i) + suffix
    if i.startswith("-") and i != "-1":
        pass
    if r == "0":
        return imag
    return r + ("" if imag.startswith("-") else "+") + imag


def _suffix(*sufs: str) -> str:
    if len(set(sufs)) > 1:
        raise XlRaise(E.VALUE)
    return sufs[0]


@fn("COMPLEX", 2, 3)
def f_complex(ctx: Any, re_: Any, im_: Any, suf: Any = None) -> str:
    s = "i" if suf is None or scalar(ctx, suf) in (None, "") else to_str(scalar(ctx, suf))
    if s not in ("i", "j"):
        raise XlRaise(E.VALUE)
    return fmt(complex(num(ctx, re_), num(ctx, im_)), s)


@fn("IMREAL", 1, 1)
def f_imreal(ctx: Any, z: Any) -> float:
    return _get(ctx, z)[0].real


@fn("IMAGINARY", 1, 1)
def f_imaginary(ctx: Any, z: Any) -> float:
    return _get(ctx, z)[0].imag


@fn("IMABS", 1, 1)
def f_imabs(ctx: Any, z: Any) -> float:
    return abs(_get(ctx, z)[0])


@fn("IMARGUMENT", 1, 1)
def f_imarg(ctx: Any, z: Any) -> float:
    v = _get(ctx, z)[0]
    if v == 0:
        raise XlRaise(E.DIV0)
    return cmath.phase(v)


@fn("IMCONJUGATE", 1, 1)
def f_imconj(ctx: Any, z: Any) -> str:
    v, s = _get(ctx, z)
    return fmt(v.conjugate(), s)


def _unary(name: str, f: Any, *, zero_div: bool = False) -> None:
    def impl(ctx: Any, z: Any) -> str:
        v, s = _get(ctx, z)
        try:
            return fmt(f(v), s)
        except (ValueError, OverflowError, ZeroDivisionError):
            raise XlRaise(E.NUM) from None

    fn(name, 1, 1)(impl)


_unary("IMSQRT", cmath.sqrt)
_unary("IMEXP", cmath.exp)
_unary("IMLN", cmath.log)
_unary("IMLOG10", cmath.log10)
_unary("IMLOG2", lambda v: cmath.log(v) / math.log(2))
_unary("IMSIN", cmath.sin)
_unary("IMCOS", cmath.cos)
_unary("IMTAN", cmath.tan)
_unary("IMSINH", cmath.sinh)
_unary("IMCOSH", cmath.cosh)
_unary("IMSEC", lambda v: 1 / cmath.cos(v))
_unary("IMCSC", lambda v: 1 / cmath.sin(v))
_unary("IMCOT", lambda v: 1 / cmath.tan(v))
_unary("IMSECH", lambda v: 1 / cmath.cosh(v))
_unary("IMCSCH", lambda v: 1 / cmath.sinh(v))


@fn("IMSUM", 1, -1)
def f_imsum(ctx: Any, *zs: Any) -> str:
    parts = [_get(ctx, z) for z in zs]
    return fmt(sum((p[0] for p in parts), 0j), _suffix(*[p[1] for p in parts]))


@fn("IMSUB", 2, 2)
def f_imsub(ctx: Any, a: Any, b: Any) -> str:
    (x, s1), (y, s2) = _get(ctx, a), _get(ctx, b)
    return fmt(x - y, _suffix(s1, s2))


@fn("IMPRODUCT", 1, -1)
def f_improduct(ctx: Any, *zs: Any) -> str:
    parts = [_get(ctx, z) for z in zs]
    out = 1 + 0j
    for p in parts:
        out *= p[0]
    return fmt(out, _suffix(*[p[1] for p in parts]))


@fn("IMDIV", 2, 2)
def f_imdiv(ctx: Any, a: Any, b: Any) -> str:
    (x, s1), (y, s2) = _get(ctx, a), _get(ctx, b)
    if y == 0:
        raise XlRaise(E.NUM)
    return fmt(x / y, _suffix(s1, s2))


@fn("IMPOWER", 2, 2)
def f_impower(ctx: Any, z: Any, n: Any) -> str:
    v, s = _get(ctx, z)
    p = num(ctx, n)
    if v == 0:
        if p > 0:
            return fmt(0j, s)
        raise XlRaise(E.NUM)
    try:
        if p == int(p) and abs(p) <= 1024:
            return fmt(v ** int(p), s)  # whole powers by repeated multiplication: exact for small cases
        return fmt(cmath.exp(p * cmath.log(v)), s)
    except OverflowError:
        raise XlRaise(E.NUM) from None


# -- Bessel functions (integral forms: periodic trapezoid converges very fast) -----------------------------
def _order(ctx: Any, n: Any) -> int:
    k = integer(ctx, n)
    if k < 0:
        raise XlRaise(E.NUM)
    return k


@fn("BESSELJ", 2, 2)
def f_besselj(ctx: Any, x: Any, n: Any) -> float:
    v, k = num(ctx, x), _order(ctx, n)
    m = int(2 * (abs(v) + k)) + 64
    return math.fsum(math.cos(k * t - v * math.sin(t)) for t in (2 * math.pi * j / m for j in range(m))) / m


@fn("BESSELI", 2, 2)
def f_besseli(ctx: Any, x: Any, n: Any) -> float:
    v, k = num(ctx, x), _order(ctx, n)
    m = int(2 * (abs(v) + k)) + 64
    return math.fsum(math.exp(v * math.cos(t)) * math.cos(k * t) for t in (2 * math.pi * j / m for j in range(m))) / m


def _half_line(f: Any, h: float) -> float:
    """Trapezoid over [0, inf) of a rapidly decaying smooth f (double-exponentially small at the end)."""
    total, t = 0.5 * f(0.0), h
    while t < 60:
        term = f(t)
        total += term
        if abs(term) < 1e-18 * max(abs(total), 1e-300) and t > 1:
            break
        t += h
    return float(total * h)


@fn("BESSELK", 2, 2)
def f_besselk(ctx: Any, x: Any, n: Any) -> float:
    v, k = num(ctx, x), _order(ctx, n)
    if v <= 0:
        raise XlRaise(E.NUM)

    def f(t: float) -> float:
        e = -v * math.cosh(t)
        return 0.0 if e < -700 else math.exp(e) * math.cosh(k * t)

    return _half_line(f, 0.01)


@fn("BESSELY", 2, 2)
def f_bessely(ctx: Any, x: Any, n: Any) -> float:
    v, k = num(ctx, x), _order(ctx, n)
    if v <= 0:
        raise XlRaise(E.NUM)
    m = 4000  # Simpson on [0, pi]
    h = math.pi / m

    def g(t: float) -> float:
        return math.sin(v * math.sin(t) - k * t)

    s = g(0.0) + g(math.pi) + sum((4 if j % 2 else 2) * g(j * h) for j in range(1, m))
    first = s * h / 3 / math.pi

    top = math.asinh(745.0 / v) + 1.0  # beyond this the integrand underflows to 0
    steps = 8000

    def f(t: float) -> float:
        e = k * t - v * math.sinh(t)
        e2 = -k * t - v * math.sinh(t)
        return math.exp(e) + (1.0 if k % 2 == 0 else -1.0) * math.exp(e2) if e > -745 else 0.0

    hh = top / steps
    tail = f(0.0) + f(top) + sum((4 if j % 2 else 2) * f(j * hh) for j in range(1, steps))
    return first - tail * hh / 3 / math.pi
