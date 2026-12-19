"""LINEST / LOGEST / F.TEST, checked against hand-worked numbers (no reference library is installed)."""
from __future__ import annotations

import pytest

from .envkit import DictEnv, ev, show


def env():
    cells = {}
    ys = [1.0, 3.0, 2.0, 5.0, 4.0]
    for i, y in enumerate(ys):
        cells[(0, i, 0)] = y            # A: y
        cells[(0, i, 1)] = float(i + 1)  # B: x = 1..5
    for i, (a, b) in enumerate([(1, 1), (2, 1), (1, 2), (3, 2), (2, 3)]):  # C, D: two variables
        cells[(0, i, 2)], cells[(0, i, 3)] = float(a), float(b)
        cells[(0, i, 4)] = 1 + 2 * a + 3 * b  # E: exact combination
    for i in range(4):
        cells[(0, i, 5)] = 2 * 3.0**i  # F: 2*3^x
        cells[(0, i, 6)] = float(i)     # G: x = 0..3
    return DictEnv(cells)


E = env()


def at(formula, r, c):
    return f"INDEX({formula},{r},{c})"


@pytest.mark.parametrize("formula,expected", [
    (at("LINEST(A1:A5,B1:B5)", 1, 1), 0.8), (at("LINEST(A1:A5,B1:B5)", 1, 2), 0.6),
    (at("LINEST(A1:A5,B1:B5,TRUE,TRUE)", 2, 1), 0.34641016), (at("LINEST(A1:A5,B1:B5,TRUE,TRUE)", 2, 2), 1.14891253),
    (at("LINEST(A1:A5,B1:B5,TRUE,TRUE)", 3, 1), 0.64), (at("LINEST(A1:A5,B1:B5,TRUE,TRUE)", 3, 2), 1.09544512),
    (at("LINEST(A1:A5,B1:B5,TRUE,TRUE)", 4, 1), 5.33333333), (at("LINEST(A1:A5,B1:B5,TRUE,TRUE)", 4, 2), 3.0),
    (at("LINEST(A1:A5,B1:B5,TRUE,TRUE)", 5, 1), 6.4), (at("LINEST(A1:A5,B1:B5,TRUE,TRUE)", 5, 2), 3.6),
    (at("LINEST(E1:E5,C1:D5,TRUE,TRUE)", 3, 3), "#N/A"),
    # two variables: the LAST variable comes first, the intercept last (like Excel)
    (at("LINEST(E1:E5,C1:D5)", 1, 1), 3.0), (at("LINEST(E1:E5,C1:D5)", 1, 2), 2.0), (at("LINEST(E1:E5,C1:D5)", 1, 3), 1.0),
    # without an intercept
    (at("LINEST(A1:A5,B1:B5,FALSE)", 1, 1), 53 / 55), (at("LINEST(A1:A5,B1:B5,FALSE)", 1, 2), 0.0),
    # growth
    (at("LOGEST(F1:F4,G1:G4)", 1, 1), 3.0), (at("LOGEST(F1:F4,G1:G4)", 1, 2), 2.0),
    ("COLUMNS(LINEST(E1:E5,C1:D5))", 3.0), ("ROWS(LINEST(E1:E5,C1:D5,TRUE,TRUE))", 5.0),
    ("LINEST(A1:A5,A1:A5*0)", "#NUM!"),  # collinear: all x equal -> cannot be solved
])
def test_regression(formula, expected):
    got = show(ev(formula, E))
    if isinstance(expected, float):
        assert got == pytest.approx(expected, rel=1e-7, abs=1e-9), formula
    else:
        assert got == expected


def test_f_test_is_symmetric_and_a_probability():
    env2 = DictEnv({(0, i, 0): v for i, v in enumerate([6.0, 7, 9, 15, 21])} | {(0, i, 1): v for i, v in enumerate([20.0, 28, 31, 38, 40])})
    p = ev("F.TEST(A1:A5,B1:B5)", env2)
    assert p == pytest.approx(0.6483, abs=1e-3)  # Microsoft's documented example
    assert ev("F.TEST(B1:B5,A1:A5)", env2) == pytest.approx(p)


@pytest.mark.parametrize("formula,expected", [
    ('IMSUM("3+4i","5-3i")', "8+i"), ('IMPRODUCT("1+2i","3+4i")', "-5+10i"), ('IMDIV("-238+240i","10+24i")', "5+12i"),
    ('IMPOWER("2+3i",3)', "-46+9i"), ('IMSQRT("1+i")', "1.09868411346781+0.455089860562227i"),
    ('IMCONJUGATE("3-4i")', "3+4i"), ('IMSUM("5","j")', "#VALUE!"), ('IMABS("abc")', "#NUM!"), ('IMREAL("i")', 0.0), ('IMAGINARY("-j")', -1.0),
    ("COMPLEX(0,-1,\"j\")", "-j"), ("COMPLEX(2,0)", "2"), ('IMDIV("1","0")', "#NUM!"),
    ("BESSELJ(1.9,2)", 0.329925728), ("BESSELI(1.5,1)", 0.981666429), ("BESSELK(1.5,1)", 0.27738780), ("BESSELY(2.5,1)", 0.145918138),
    ("BESSELY(1,0)", 0.0882569642), ("BESSELJ(1,0)", 0.7651976866), ("BESSELK(0,1)", "#NUM!"), ("BESSELJ(1,-1)", "#NUM!"),
])
def test_complex_and_bessel(formula, expected):
    got = show(ev(formula, E))
    if isinstance(expected, float):
        assert got == pytest.approx(expected, rel=1e-7, abs=1e-9), formula
    else:
        assert got == expected
