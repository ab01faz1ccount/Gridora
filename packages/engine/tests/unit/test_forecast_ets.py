"""FORECAST.ETS family: trend, seasonality, gaps, duplicates, options and errors."""
from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
from gridora_contracts.models import Window
from support import make_xlsx, sheet_doc

from gridora_engine import create_engine

# 24 months of a rising line with a clear 4-step season
SEASON = [10, 20, 15, 5]
SERIES = [100 + 2 * i + SEASON[i % 4] for i in range(24)]


def run(ys: list[float | None], xs: list[float], formulas: list[str]) -> list[object]:
    rows = []
    for i, (y, x) in enumerate(zip(ys, xs, strict=True), start=1):
        cy = f'<c r="A{i}"><v>{y}</v></c>' if y is not None else ""
        cells = cy + f'<c r="B{i}"><v>{x}</v></c>'
        if i <= len(formulas):
            cells += f'<c r="D{i}"><f>{formulas[i - 1].replace("&", "&amp;").replace("<", "&lt;")}</f></c>'
        rows.append(f'<row r="{i}">{cells}</row>')
    extra = len(formulas) - len(ys)
    for j in range(max(0, extra)):
        i = len(ys) + 1 + j
        rows.append(f'<row r="{i}"><c r="D{i}"><f>{formulas[i - 1]}</f></c></row>')
    with tempfile.TemporaryDirectory() as tmp:
        eng = create_engine({})
        h, wb, _ = eng.import_xlsx(make_xlsx(Path(tmp) / "f.xlsx", sheet_doc("".join(rows))))
        eng.recalculate(h)
        n = max(len(ys), len(formulas))
        cells = eng.get_cells(h, wb.sheets[0].id, Window(row0=0, col0=3, rows=n, cols=1)).cells
    out: dict[int, object] = {}
    for c in cells:
        if c.v is None:
            continue
        out[c.r] = c.v.n if c.v.k == "num" else (c.v.e if c.v.k == "err" else c.v.k)
    return [out.get(i) for i in range(len(formulas))]


def one(ys, xs, formula):
    return run(ys, xs, [formula])[0]


XS = list(range(1, 25))
RNG = "A1:A24"
TL = "B1:B24"


def test_a_pure_line_is_continued_exactly():
    ys = [3 + 2 * i for i in range(12)]
    v = one(ys, list(range(1, 13)), "FORECAST.ETS(15,A1:A12,B1:B12,0)")
    assert v == pytest.approx(3 + 2 * 14, abs=0.05)


def test_the_season_is_found_and_repeated():
    got = run(SERIES, XS, [f"FORECAST.ETS({25 + k},{RNG},{TL})" for k in range(4)])
    want = [100 + 2 * (24 + k) + SEASON[k % 4] for k in range(4)]
    for g, w in zip(got, want, strict=True):
        assert g == pytest.approx(w, abs=1.5)
    assert one(SERIES, XS, f"FORECAST.ETS.SEASONALITY({RNG},{TL})") == 4


def test_no_season_asked_means_a_plain_trend():
    assert one(SERIES, XS, f"FORECAST.ETS.SEASONALITY({RNG},{TL})") == 4
    v = one(SERIES, XS, f"FORECAST.ETS(26,{RNG},{TL},0)")
    assert 100 + 2 * 25 - 5 < v < 100 + 2 * 25 + 25  # a straight-ish line, the season is not in it


def test_a_given_season_length_is_used():
    v4 = one(SERIES, XS, f"FORECAST.ETS(26,{RNG},{TL},4)")
    assert v4 == pytest.approx(100 + 2 * 25 + SEASON[1], abs=1.5)
    assert one(SERIES, XS, f"FORECAST.ETS.STAT({RNG},{TL},9,4)") == 4


def test_the_stats_make_sense():
    a = one(SERIES, XS, f"FORECAST.ETS.STAT({RNG},{TL},1)")
    assert 0 <= a <= 1
    assert one(SERIES, XS, f"FORECAST.ETS.STAT({RNG},{TL},8)") == 1
    mae = one(SERIES, XS, f"FORECAST.ETS.STAT({RNG},{TL},6)")
    rmse = one(SERIES, XS, f"FORECAST.ETS.STAT({RNG},{TL},7)")
    assert 0 <= mae <= rmse
    assert one(SERIES, XS, f"FORECAST.ETS.STAT({RNG},{TL},4)") < 1  # better than repeating the last period
    assert one(SERIES, XS, f"FORECAST.ETS.STAT({RNG},{TL},99)") == "#NUM!"


def test_the_interval_grows_with_distance_and_confidence():
    noisy = [v + (1.5 if i % 3 == 0 else -1.0) for i, v in enumerate(SERIES)]
    near = one(noisy, XS, f"FORECAST.ETS.CONFINT(25,{RNG},{TL},0.95)")
    far = one(noisy, XS, f"FORECAST.ETS.CONFINT(40,{RNG},{TL},0.95)")
    wide = one(noisy, XS, f"FORECAST.ETS.CONFINT(25,{RNG},{TL},0.99)")
    assert 0 < near < far and near < wide
    assert one(noisy, XS, f"FORECAST.ETS.CONFINT(25,{RNG},{TL},1.5)") == "#NUM!"


def test_gaps_are_filled_and_duplicates_combined():
    ys = [3 + 2 * i for i in range(12)]
    ys_gap = ys[:5] + ys[6:]
    xs_gap = list(range(1, 6)) + list(range(7, 13))
    v = one(ys_gap, xs_gap, "FORECAST.ETS(14,A1:A11,B1:B11,0)")
    assert v == pytest.approx(3 + 2 * 13, abs=0.1)
    dup = ys + [3 + 2 * 11]
    v = one(dup, list(range(1, 13)) + [12], "FORECAST.ETS(14,A1:A13,B1:B13,0,1,1)")
    assert v == pytest.approx(3 + 2 * 13, abs=0.1)


def test_dates_work_as_the_timeline():
    ys = [10 + i for i in range(12)]
    xs = [45000 + 7 * i for i in range(12)]
    assert one(ys, xs, f"FORECAST.ETS({45000 + 7 * 14},A1:A12,B1:B12,0)") == pytest.approx(24, abs=0.05)


def test_errors():
    ys = [1.0, 2, 3, 4, 5, 6]
    assert one(ys, [1, 2, 3, 4, 5, 6], "FORECAST.ETS(8,A1:A6,B1:B5)") == "#N/A"
    assert one(ys, [1, 2, 3.5, 4, 5, 6.5], "FORECAST.ETS(8,A1:A6,B1:B6)") == "#NUM!"  # not an even step
    assert one(ys, [1, 2, 3, 4, 5, 6], "FORECAST.ETS(0,A1:A6,B1:B6)") == "#NUM!"  # before the data
    assert one(ys, [1, 2, 3, 4, 5, 6], "FORECAST.ETS(8,A1:A6,B1:B6,9)") == "#NUM!"  # season longer than the data
    assert one([1.0, 2], [1, 2], "FORECAST.ETS(3,A1:A2,B1:B2)") == "#NUM!"  # too little data


def test_a_target_inside_the_data_gives_the_fitted_value():
    v = one(SERIES, XS, f"FORECAST.ETS(12,{RNG},{TL},4)")
    assert v == pytest.approx(SERIES[11], abs=3)
