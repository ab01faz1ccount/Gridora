"""Rule based suggestions: which operation would help with this data (contract 0.9.0, docs/SUGGESTIONS.md).

Plain counting over a Polars frame, no model, no network, deterministic. A rule only ever *proposes* an operation with
its parameters filled in; nothing is applied, and the screen opens the normal operation panel (with its preview) when the
person accepts. Evidence is counts only; `params` carry the two spellings of a similar-spelling suggestion, because the operation needs them.

Every rule is one function that returns candidates, so a rule can be read, tested and tuned on its own. A candidate
that the real operation would reject, or that would change nothing, is dropped by the executor before it is shown.
"""
from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Optional

import polars as pl
from gridora_contracts.models import Suggestion

from .conversions import convert_column, looks_jalali
from .errors import DataOpsError
from .persian.chars import ARABIC_INDIC_DIGITS, PERSIAN_DIGITS

SAMPLE_ROWS = 100_000        # above this a seeded sample is profiled (and `sampled` is reported)
SAMPLE_SEED = 20_261_203
SHARE_MIN = 0.8              # "most of the column" (R5, R6, R7, R9)
RELEVANCE_OTHER = 0.6        # a column the person did not select still counts, a little less
MAX_PER_OPERATION = 3        # clean_text alone has three rules (spaces, Arabic letters, mixed digits)
_ID_NAME = re.compile(r"(^|[\s_\-.])(id|code|no|number|uuid|phone|mobile|tel|zip|postal)($|[\s_\-.])|شناسه|کد|تلفن|موبایل|همراه|شماره|پستی",
                      re.IGNORECASE)
_SPACES = r"^[\s\u00a0\u202f]|[\s\u00a0\u202f]$|[\s\u00a0\u202f]{2,}|\u00a0|\u202f"
_ARABIC_LETTERS = "\u064a\u0649\u0643"  # Arabic yeh, alef maksura, kaf
_DELIMITERS = [",", ";", "|"]
_FIRST = {"نام", "first name", "firstname", "first_name"}
_LAST = {"نام خانوادگی", "نام‌خانوادگی", "last name", "lastname", "last_name", "surname"}

Rule = Callable[["Profile"], list["Candidate"]]


@dataclass
class Candidate:
    rule: str
    operation: str
    params: dict[str, Any]
    columns: list[str]
    n: int                      # affected cells / rows
    confidence: float
    evidence: dict[str, Any] = field(default_factory=dict)


@dataclass
class Profile:
    frame: pl.DataFrame
    rows: int                   # rows of the whole source (not of the sample)
    selected: Optional[list[str]]
    text: list[str]             # String columns
    _cache: dict[str, Any] = field(default_factory=dict)

    def considered(self) -> list[str]:
        return self.selected if self.selected else list(self.frame.columns)

    def live(self, name: str) -> pl.Series:
        """Non-empty text of a column."""
        s = self.frame[name].drop_nulls()
        return s.filter(s.str.strip_chars() != "") if s.dtype == pl.String else s

    def relevance(self, columns: list[str]) -> float:
        if not self.selected:
            return 1.0
        return 1.0 if any(c in self.selected for c in columns) else RELEVANCE_OTHER


# ------------------------------------------------------------------ helpers
def _count(frame: pl.DataFrame, name: str, expr: pl.Expr) -> int:
    return int(frame.select(expr.fill_null(False).sum().alias("n"))["n"][0] or 0)


def _parse_share(profile: Profile, name: str, to: str) -> tuple[int, int]:
    """(convertible, live) using the real converter, so a suggestion never promises a conversion that would fail."""
    key = f"parse:{name}:{to}"
    cached: Optional[tuple[int, int]] = profile._cache.get(key)
    if cached is not None:
        return cached
    live = profile.live(name)
    out = (0, len(live))
    if len(live):
        try:
            conv = convert_column(live.to_frame(name), name, to, on_error="null")
            out = (len(live) - conv.bad, len(live))
        except DataOpsError:
            out = (0, len(live))
    profile._cache[key] = out
    return out


def _digit_scripts(s: pl.Series) -> dict[str, int]:
    f = s.to_frame("v")
    return {
        "to_latin": _count(f, "v", pl.col("v").str.contains(r"[0-9]")),
        "to_persian": _count(f, "v", pl.col("v").str.contains(f"[{PERSIAN_DIGITS}]")),
        "to_arabic_indic": _count(f, "v", pl.col("v").str.contains(f"[{ARABIC_INDIC_DIGITS}]")),
    }


# ------------------------------------------------------------------ rules
def r_duplicates(p: Profile) -> list[Candidate]:
    cols = p.considered()
    if p.selected and len(cols) == 1 and _ID_NAME.search(cols[0]):
        return []  # one key-like column: a repeated id is usually not "the same row twice"
    if p.rows < 2 or not cols:
        return []
    kept = p.frame.select(cols).unique(maintain_order=False).height
    n = p.frame.height - kept
    if n < 1:
        return []
    return [Candidate("duplicates", "remove_duplicates", {"columns": list(p.selected or [])}, list(p.selected or []), n, 0.9,
                      {"n": n, "share": round(n / p.frame.height, 3)})]


def _text_cols(p: Profile) -> list[str]:
    return [c for c in p.considered() if c in p.text]


def r_spaces(p: Profile) -> list[Candidate]:
    hit: dict[str, int] = {}
    for c in _text_cols(p):
        n = _count(p.frame, c, pl.col(c).str.contains(_SPACES))
        if n:
            hit[c] = n
    if not hit:
        return []
    n = sum(hit.values())
    return [Candidate("spaces", "clean_text", {"columns": list(hit), "trim": True, "collapse_spaces": True, "nbsp_to_space": True},
                      list(hit), n, 0.9, {"n": n, "columns": len(hit)})]


def r_arabic_letters(p: Profile) -> list[Candidate]:
    hit: dict[str, int] = {}
    for c in _text_cols(p):
        n = _count(p.frame, c, pl.col(c).str.contains(f"[{_ARABIC_LETTERS}]"))
        if n:
            hit[c] = n
    if not hit:
        return []
    n = sum(hit.values())
    return [Candidate("arabic_letters", "clean_text", {"columns": list(hit), "arabic_letters_to_persian": True},
                      list(hit), n, 0.95, {"n": n, "columns": len(hit)})]


def r_mixed_digits(p: Profile) -> list[Candidate]:
    out: list[Candidate] = []
    hit: dict[str, str] = {}
    n_total = 0
    for c in _text_cols(p):
        counts = _digit_scripts(p.live(c))
        present = {k: v for k, v in counts.items() if v}
        if len(present) >= 2:
            major = max(present, key=lambda k: (present[k], k))
            hit[c] = major
            n_total += sum(v for k, v in present.items() if k != major)
    if not hit:
        return out
    # one candidate per target script (clean_text takes a single `digits` value)
    by: dict[str, list[str]] = {}
    for c, m in hit.items():
        by.setdefault(m, []).append(c)
    for m in sorted(by):
        out.append(Candidate("mixed_digits", "clean_text", {"columns": by[m], "digits": m}, by[m], n_total, 0.85,
                             {"n": n_total, "columns": len(by[m])}))
    return out


def _skip_numeric_text(name: str) -> bool:
    return bool(_ID_NAME.search(name))


def r_numbers_as_text(p: Profile) -> list[Candidate]:
    out = []
    for c in _text_cols(p):
        if _skip_numeric_text(c):
            continue
        ok, live = _parse_share(p, c, "float64")
        if live < 2 or ok / live < SHARE_MIN:
            continue
        # whole numbers => int64, otherwise float64 (decided by the data)
        whole = True
        try:
            conv = convert_column(p.live(c).to_frame(c), c, "float64", on_error="null").frame[c].drop_nulls()
            whole = bool(len(conv)) and bool((conv == conv.floor()).all()) and bool((conv.abs() < 9e15).all())
        except DataOpsError:
            continue
        out.append(Candidate("numbers_as_text", "change_type", {"column": c, "to": "int64" if whole else "float64", "on_error": "null"},
                             [c], ok, 0.8, {"n": ok, "share": round(ok / live, 3)}))
    return out


def r_dates_as_text(p: Profile) -> list[Candidate]:
    out = []
    for c in _text_cols(p):
        ok, live = _parse_share(p, c, "date")
        if live < 2 or ok / live < SHARE_MIN:
            continue
        out.append(Candidate("dates_as_text", "change_type", {"column": c, "to": "date", "on_error": "null"}, [c], ok, 0.8,
                             {"n": ok, "share": round(ok / live, 3)}))
    return out


def r_jalali_text(p: Profile) -> list[Candidate]:
    out = []
    for c in _text_cols(p):
        live = p.live(c)
        if len(live) < 2:
            continue
        n = _count(live.to_frame(c), c, looks_jalali(pl.col(c)))
        if n / len(live) < SHARE_MIN:
            continue
        out.append(Candidate("jalali_dates", "convert_calendar", {"column": c, "direction": "from_jalali", "on_error": "null"}, [c], n, 0.85,
                             {"n": n, "share": round(n / len(live), 3)}))
    return out


def r_fill_down(p: Profile) -> list[Candidate]:
    out = []
    for c in _text_cols(p):
        col = p.frame[c]
        blank = col.is_null() | (col.str.strip_chars() == "")
        nb = int(blank.sum())
        share = nb / max(len(col), 1)
        if nb < 3 or not 0.1 <= share <= 0.9:
            continue
        flags = blank.to_list()
        seen = False
        below = 0
        for b in flags:
            if not b:
                seen = True
            elif seen:
                below += 1
        live = len(col) - nb
        # a grouping column: few written values spread over many rows, blanks below a value
        if below >= 3 and below / nb >= 0.9 and live <= len(col) * 0.5:
            out.append(Candidate("fill_down", "fill", {"columns": [c], "mode": "down"}, [c], below, 0.7,
                                 {"n": below, "share": round(share, 3)}))
    return out


def r_delimited(p: Profile) -> list[Candidate]:
    out = []
    for c in _text_cols(p):
        live = p.live(c)
        if len(live) < 3:
            continue
        if _parse_share(p, c, "float64")[0] / len(live) >= SHARE_MIN:
            continue  # 1,234 is a number
        f = live.to_frame(c)
        for d in _DELIMITERS:
            parts = pl.col(c).str.split(d).list.len()
            n = _count(f, c, parts.is_between(2, 6))
            words = _count(f, c, pl.col(c).str.count_matches(r"\s") >= 6)
            if n / len(live) >= SHARE_MIN and words / len(live) < 0.2:
                out.append(Candidate("delimited", "split_column", {"column": c, "mode": "delimiter", "delimiter": d, "trim_parts": True},
                                     [c], n, 0.6, {"n": n, "share": round(n / len(live), 3), "d": d}))
                break
    return out


def r_name_parts(p: Profile) -> list[Candidate]:
    cols = list(p.frame.columns)
    low = {c: c.strip().lower() for c in cols}
    for i in range(len(cols) - 1):
        if low[cols[i]] in _FIRST and low[cols[i + 1]] in _LAST or low[cols[i]] in _LAST and low[cols[i + 1]] in _FIRST:
            if p.selected and not (cols[i] in p.selected or cols[i + 1] in p.selected):
                continue
            return [Candidate("name_parts", "merge_columns", {"columns": [cols[i], cols[i + 1]], "separator": " ", "output_name": "نام کامل"},
                              [cols[i], cols[i + 1]], p.rows, 0.5, {"n": p.rows})]
    return []


def _within_one(a: str, b: str) -> bool:
    """True when the strings differ by at most one inserted, deleted or replaced character."""
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    i = 0
    while i < min(la, lb) and a[i] == b[i]:
        i += 1
    if la == lb:
        return a[i + 1:] == b[i + 1:]
    return a[i + 1:] == b[i:] if la > lb else a[i:] == b[i + 1:]


SIMILAR_MIN_LEN = 6        # shorter names differ by one letter and are still different names (رضا / رضی)
SIMILAR_RARE_RATIO = 5     # the odd spelling must be at least this many times rarer than the usual one
SIMILAR_MAX_DISTINCT = 5000


def r_similar_spelling(p: Profile) -> list[Candidate]:
    """One spelling that is one letter away from a much more common one in a repeated-values column: a typo. The suggestion
    prefills the commonest such pair; a column can need it several times, so \"check again\" shows the next one."""
    out = []
    for c in _text_cols(p):
        live = p.live(c)
        if len(live) < 6:
            continue
        vc = live.value_counts()
        distinct = vc.height
        if distinct < 3 or distinct > SIMILAR_MAX_DISTINCT or distinct > len(live) * 0.7:
            continue
        items = [(v.strip(), int(n)) for v, n in zip(vc[c].to_list(), vc["count"].to_list(), strict=True)
                 if isinstance(v, str) and len(v.strip()) >= SIMILAR_MIN_LEN and not any(ch.isdigit() for ch in v)]
        by_len: dict[int, list[tuple[str, int]]] = {}
        for v, n in items:
            by_len.setdefault(len(v), []).append((v, n))
        pairs: list[tuple[int, str, str]] = []  # (rare count, rare, usual)
        for v, n in items:
            best: Optional[tuple[str, int]] = None
            for length in (len(v) - 1, len(v), len(v) + 1):
                for w, m in by_len.get(length, []):
                    if w != v and m >= n * SIMILAR_RARE_RATIO and _within_one(v, w) and (best is None or (m, w) > (best[1], best[0])):
                        best = (w, m)
            if best is not None:
                pairs.append((n, v, best[0]))
        if not pairs:
            continue
        pairs.sort(key=lambda t: (-t[0], t[1]))
        total = sum(n for n, _, _ in pairs)
        _, rare, usual = pairs[0]
        out.append(Candidate("similar_spelling", "find_replace",
                             {"columns": [c], "find": rare, "replace": usual, "match": "whole", "case_sensitive": True},
                             [c], total, 0.55, {"n": total, "groups": len(pairs)}))
    return out


RULES: list[Rule] = [r_duplicates, r_spaces, r_arabic_letters, r_mixed_digits, r_numbers_as_text, r_dates_as_text, r_jalali_text,
                     r_fill_down, r_delimited, r_name_parts, r_similar_spelling]


# ------------------------------------------------------------------ ranking
def _impact(n: int, rows: int) -> float:
    """Grows with the share of affected cells, log scaled so one bad cell in a million rows does not beat 12 duplicates in a hundred."""
    return min(1.0, math.log1p(n) / math.log1p(max(rows, 2)))


def suggest_frame(frame: pl.DataFrame, selected: Optional[list[str]], limit: int) -> tuple[list[Suggestion], int, bool]:
    """Profile `frame` (a seeded sample when it is large) and return the ranked suggestions, the row count and `sampled`."""
    rows = frame.height
    sampled = False
    work = frame
    if rows > SAMPLE_ROWS:
        work = frame.sample(n=SAMPLE_ROWS, seed=SAMPLE_SEED)
        sampled = True
    sel = [c for c in (selected or []) if c in frame.columns] or None
    prof = Profile(work, rows, sel, [c for c in work.columns if work.schema[c] == pl.String])
    cands: list[Candidate] = []
    for rule in RULES:
        cands.extend(rule(prof))
    scored: list[tuple[float, Candidate]] = []
    for c in cands:
        n = round(c.n * rows / work.height) if sampled and work.height else c.n  # scale counts back to the whole source
        c.n = n
        c.evidence = {**c.evidence, "n": n}
        score = c.confidence * (0.3 + 0.7 * _impact(n, rows)) * prof.relevance(c.columns or list(frame.columns))
        scored.append((score, c))
    # ties break by operation id, then rule, then columns: the answer is deterministic
    scored.sort(key=lambda t: (-round(t[0], 6), t[1].operation, t[1].rule, t[1].columns))
    per_op: dict[str, int] = {}
    out: list[Suggestion] = []
    for score, c in scored:
        if per_op.get(c.operation, 0) >= MAX_PER_OPERATION:
            continue
        per_op[c.operation] = per_op.get(c.operation, 0) + 1
        out.append(Suggestion(rule=c.rule, operation=c.operation, params=c.params, columns=c.columns, score=round(score, 4),
                              evidence=c.evidence))
        if len(out) >= limit:
            break
    return out, rows, sampled
