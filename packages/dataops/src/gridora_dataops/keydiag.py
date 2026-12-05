"""Why did rows not find a match? (contract 0.12.0)

A join, a lookup or a comparison can leave rows without a partner for dull reasons: a space at the end, an Arabic yeh
instead of a Persian one, a capital letter. This module counts the rows that found no match and, for text keys, says
which of those reasons would have been enough to match them, together with the setting that fixes it. Counts only
(never a cell value), deterministic, read only: the person still decides.

A cause is only reported when the matching setting is OFF (if "ignore spaces" is on, spaces are not the reason).
"""
from __future__ import annotations

import polars as pl
from gridora_contracts.models import Warning_

from .ops_common import text_key

MAX_DISTINCT_UNMATCHED = 5_000     # distinct unmatched values that are looked at
MAX_DISTINCT_OTHER_SIDE = 400_000  # distinct values of the other table that are indexed

# option -> (setting turned on to fix it, in order of how obvious it is to a person)
CAUSES = (("edge_space", "trim", True), ("variant", "ignore_variants", True), ("case", "case_sensitive", False))


def _normal(values: list[str], *, trim: bool, ignore_variants: bool, case_sensitive: bool) -> list[str | None]:
    frame = pl.DataFrame({"v": pl.Series("v", values, dtype=pl.String)})
    return frame.select(text_key(pl.col("v"), trim=trim, case_sensitive=case_sensitive, ignore_variants=ignore_variants))["v"].to_list()


def _causes(unmatched: pl.DataFrame, column: str, other_raw: pl.Series, current: dict[str, bool]) -> dict[str, int]:
    """Rows (not distinct values) that one extra setting would match, per cause. `unmatched` has the raw key text
    and its row count; a row is counted under the first cause that explains it."""
    other_vals = other_raw.drop_nulls().unique()
    if other_vals.len() > MAX_DISTINCT_OTHER_SIDE:
        return {}
    vals = unmatched[column].to_list()
    counts = unmatched["count"].to_list()
    found: dict[str, int] = {}
    left_over = list(range(len(vals)))
    for cause, option, turn_on in CAUSES:
        if current.get(option) == turn_on:
            continue  # already in effect: this cannot be the reason
        settings = {**current, option: turn_on}
        other_norm = set(_normal(other_vals.to_list(), **settings))
        mine = _normal([vals[i] for i in left_over], **settings)
        still: list[int] = []
        rows = 0
        for i, m in zip(left_over, mine, strict=True):
            if m is not None and m in other_norm:
                rows += counts[i]
            else:
                still.append(i)
        if rows:
            found[cause] = rows
        left_over = still
        if not left_over:
            break
    return found


def diagnose_join(left: pl.DataFrame, right: pl.DataFrame, left_keys: list[pl.Expr], right_keys: list[pl.Expr],
                  names: list[str], left_on: list[str], right_on: list[str], how: str,
                  *, trim: bool, case_sensitive: bool, ignore_variants: bool) -> list[Warning_]:
    """Warnings that say how many rows found no partner and why (for the first key that is text)."""
    lw = left.with_columns(left_keys)
    rw = right.with_columns(right_keys)
    ul = lw.join(rw.select(names).unique(), on=names, how="anti")
    ur = rw.join(lw.select(names).unique(), on=names, how="anti")
    if ul.height == 0 and ur.height == 0:
        return []
    drops_left = how in ("inner", "right")   # unmatched left rows leave the result
    drops_right = how in ("inner", "left")
    out = [Warning_(
        code="join_unmatched", severity="warn" if (ul.height and drops_left) or (ur.height and drops_right) else "info",
        message=f"{ul.height} of {left.height} rows of the first table and {ur.height} of {right.height} rows of the "
                "second table found no match.",
        params={"left": ul.height, "left_total": left.height, "right": ur.height, "right_total": right.height, "how": how})]
    text_pair = next(((a, b) for a, b in zip(left_on, right_on, strict=True)
                      if left.schema[a] == pl.String and right.schema[b] == pl.String), None)
    if text_pair is None:
        return out
    a, b = text_pair
    current = {"trim": trim, "ignore_variants": ignore_variants, "case_sensitive": case_sensitive}
    for side, df, col, other in (("left", ul, a, right[b]), ("right", ur, b, left[a])):
        if df.height == 0:
            continue
        counts = df.get_column(col).drop_nulls().value_counts(sort=True).head(MAX_DISTINCT_UNMATCHED)
        if counts.height == 0:
            continue
        found = _causes(counts, col, other, current)
        for cause, option, turn_on in CAUSES:
            rows = found.get(cause, 0)
            if rows:
                out.append(Warning_(
                    code=f"join_cause_{cause}", severity="info", location=col,
                    message=f"{rows} unmatched rows of the {side} table would match if '{option}' were "
                            f"{'on' if turn_on else 'off'}.",
                    params={"side": side, "rows": rows, "option": option, "value": turn_on, "column": col}))
    return out
