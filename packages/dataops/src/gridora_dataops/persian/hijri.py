"""Gregorian <-> Hijri (tabular Islamic civil calendar), for chart date axes.

The rule is the same as the one the workbook engine uses for formulas and display (`gridora_engine.formula.calendars`:
30-year cycle with leap years where (11 * year + 14) % 30 < 11), so a chart groups dates exactly the way the grid
shows them. dataops does not import the engine; a test compares the two over a wide range when the engine is installed.
It can differ by a day from the observed (moon-sighting) calendar and from Umm al-Qura. Dates before 1 Muharram 1 AH
are reported as unconvertible rather than guessed. Meant for DISTINCT dates (a few thousand), not millions of rows.
"""
from __future__ import annotations

from datetime import date
from typing import Optional

_EPOCH_SHIFT = 1948440 - 1721425  # tabular-calendar day count -> proleptic Gregorian ordinal


def _leap(y: int) -> bool:
    return (11 * y + 14) % 30 < 11


def _start(y: int) -> int:
    """Gregorian ordinal of 1 Muharram of year y."""
    return (y - 1) * 354 + (3 + 11 * y) // 30 + _EPOCH_SHIFT


def _month_off(m: int) -> int:
    return (59 * (m - 1) + 1) // 2


MIN_ORDINAL = _start(1)


def from_date(d: date) -> Optional[tuple[int, int, int]]:
    """(year, month, day) of a Gregorian date, or None before the calendar begins."""
    o = d.toordinal()
    if o < MIN_ORDINAL:
        return None
    y = int((o - MIN_ORDINAL) / 354.36667) + 1
    while _start(y) > o:
        y -= 1
    while _start(y + 1) <= o:
        y += 1
    doy = o - _start(y)
    m = 1
    while m < 12 and _month_off(m + 1) <= doy:
        m += 1
    return y, m, doy - _month_off(m) + 1


def to_date(y: int, m: int, d: int) -> Optional[date]:
    """Gregorian date of a Hijri (year, month, day); None when it is not a real date or out of range."""
    if not (1 <= y <= 9999 and 1 <= m <= 12 and 1 <= d <= (30 if m % 2 == 1 or (m == 12 and _leap(y)) else 29)):
        return None
    try:
        return date.fromordinal(_start(y) + _month_off(m) + d - 1)
    except ValueError:
        return None
