"""compare_tables: what changed between two versions of a dataset, matched by key columns.

The second dataset is `Operation.extra_targets[0]`. The result is a NEW table: one row per key, with a `status`
(`removed` = only in the first, `added` = only in the second, `changed`, `same`), the list of columns that differ and, for
every compared column, both values side by side. Neither input is modified."""
from __future__ import annotations

import polars as pl
from gridora_contracts.models import Warning_
from pydantic import Field

from ..errors import DataOpsError, pointer, verr
from ..ops_common import text_key, unique_name
from ..spec import OperationSpec, OpOutput, ParamsModel, PlanEnv

CHANGED_SEPARATOR = "، "


class CompareParams(ParamsModel):
    has_header: bool = Field(True, json_schema_extra={"x-gridora-order": 0})
    keys: list[str] = Field(min_length=1, max_length=10, json_schema_extra={
        "x-gridora-column": True, "x-gridora-widget": "column-list", "x-gridora-order": 1})
    other_keys: list[str] = Field(min_length=1, max_length=10, json_schema_extra={
        "x-gridora-column": True, "x-gridora-column-of": "extra_targets/0", "x-gridora-widget": "column-list",
        "x-gridora-order": 2})
    # the columns whose values are compared (same name in both); none chosen = every other column the two share
    compare: list[str] = Field(default_factory=list, json_schema_extra={
        "x-gridora-column": True, "x-gridora-widget": "column-list", "x-gridora-order": 3})
    include_unchanged: bool = False
    # applied to the keys AND to compared text values
    trim: bool = False
    case_sensitive: bool = True
    ignore_variants: bool = Field(False, json_schema_extra={"x-gridora-persian-option": True})


def _family(dtype: pl.DataType) -> str:
    if dtype.is_numeric():
        return "number"
    if dtype == pl.String:
        return "text"
    if isinstance(dtype, pl.Datetime):
        return "datetime"
    return str(dtype)


class CompareTablesOp(OperationSpec):
    type = "compare_tables"
    category = "analyze"
    destructive = False
    creates_table = True
    rewrites_cells = False  # only reads the range
    sheet_output = "new_table"
    extra_inputs = 1
    Params = CompareParams

    def validate_static(self, params: ParamsModel):  # type: ignore[no-untyped-def]
        assert isinstance(params, CompareParams)
        if len(params.keys) != len(params.other_keys):
            return [verr("invalid_param", pointer("params", "other_keys"), "keys and other_keys need the same number of columns")]
        if len(set(params.compare)) != len(params.compare):
            return [verr("invalid_param", pointer("params", "compare"), "a column is listed twice")]
        if set(params.compare) & set(params.keys):
            return [verr("invalid_param", pointer("params", "compare"), "a key column is not compared")]
        return []

    def plan(self, frame: pl.DataFrame, params: ParamsModel, env: PlanEnv) -> OpOutput:
        assert isinstance(params, CompareParams)
        if not env.extra_frames:
            raise DataOpsError("invalid_param", "the second dataset is missing", path=pointer("extra_targets"))
        other = env.extra_frames[0]
        opts = {"trim": params.trim, "case_sensitive": params.case_sensitive, "ignore_variants": params.ignore_variants}
        for k, (ka, kb) in enumerate(zip(params.keys, params.other_keys, strict=True)):
            if _family(frame.schema[ka]) != _family(other.schema[kb]):
                raise DataOpsError("type_mismatch", f"'{ka}' ({frame.schema[ka]}) and '{kb}' ({other.schema[kb]}) cannot be matched",
                                   path=pointer("params", "other_keys", k), hint="convert one of them with change_type first")

        warns: list[Warning_] = []
        if params.compare:
            cols = params.compare
            for c in cols:
                if c not in other.columns:
                    raise DataOpsError("unknown_column", f"the second dataset has no column '{c}'", path=pointer("params", "compare"))
        else:
            cols = [c for c in frame.columns if c in other.columns and c not in params.keys and c not in params.other_keys]
            only_a = [c for c in frame.columns if c not in other.columns and c not in params.keys]
            only_b = [c for c in other.columns if c not in frame.columns and c not in params.other_keys]
            for which, names in (("first", only_a), ("second", only_b)):
                if names:
                    warns.append(Warning_(code=f"columns_only_in_{which}", severity="info", location=", ".join(names),
                                          message=f"not compared: only the {which} dataset has {', '.join(names)}"))
        for c in cols:
            if _family(frame.schema[c]) != _family(other.schema[c]):
                raise DataOpsError("type_mismatch", f"'{c}' is {frame.schema[c]} in one dataset and {other.schema[c]} in the other",
                                   path=pointer("params", "compare"), hint="convert one of them with change_type first")

        def norm(e: pl.Expr, dtype: pl.DataType) -> pl.Expr:
            if dtype == pl.String:
                return text_key(e, **opts)
            if dtype.is_numeric():
                return e.cast(pl.Float64).round_sig_figs(15)  # equal at 15 digits, like the = operator
            return e

        def side(df: pl.DataFrame, keys: list[str], tag: str) -> pl.LazyFrame:
            """Only what the comparison needs, with the compared values kept ONCE (normalised only when they are
            compared, after the join) so a wide table does not become four times as wide in memory."""
            exprs = [norm(pl.col(k), df.schema[k]).alias(f"__k{i}") for i, k in enumerate(keys)]
            exprs += [pl.col(c).alias(f"__v_{tag}_{j}") for j, c in enumerate(cols)]
            exprs += [pl.col(k).alias(f"__kv_{tag}_{i}") for i, k in enumerate(keys)]
            return df.lazy().with_row_index(f"__{tag}").with_columns(exprs).select(
                [f"__{tag}", *[e.meta.output_name() for e in exprs]])

        a, b = side(frame, params.keys, "a"), side(other, params.other_keys, "b")
        knames = [f"__k{i}" for i in range(len(params.keys))]
        no_key = pl.any_horizontal([pl.col(n).is_null() for n in knames])
        a_null, b_null = a.filter(no_key), b.filter(no_key)
        a_ok, b_ok = a.filter(~no_key), b.filter(~no_key)
        for lf, label, ptr in ((a_ok, "first", "keys"), (b_ok, "second", "other_keys")):
            repeated = (lf.group_by(knames).len().filter(pl.col("len") > 1)
                        .select((pl.col("len") - 1).sum().fill_null(0)).collect().item())
            if repeated:
                raise DataOpsError("invalid_param", f"{repeated} key(s) appear more than once in the {label} dataset",
                                   path=pointer("params", ptr), hint="a comparison needs one row per key: remove duplicates first")
        # rows without a complete key can never be matched: they are removed / added
        both = a_ok.join(b_ok, on=knames, how="full", coalesce=True, nulls_equal=False)
        both = pl.concat([both, a_null, b_null], how="diagonal_relaxed")  # all of this stays lazy: one pass

        in_a, in_b = pl.col("__a").is_not_null(), pl.col("__b").is_not_null()
        diffs = []
        for j in range(len(cols)):
            na = norm(pl.col(f"__v_a_{j}"), frame.schema[cols[j]])
            nb = norm(pl.col(f"__v_b_{j}"), other.schema[cols[j]])
            diffs.append((na.is_null() != nb.is_null()) | (na.is_not_null() & nb.is_not_null() & (na != nb)))
        changed_cols = pl.concat_str(
            [pl.when(d).then(pl.lit(c)) for d, c in zip(diffs, cols, strict=True)], separator=CHANGED_SEPARATOR, ignore_nulls=True)
        any_diff = pl.any_horizontal(diffs) if diffs else pl.lit(False)
        status = (pl.when(in_a & ~in_b).then(pl.lit("removed")).when(in_b & ~in_a).then(pl.lit("added"))
                  .when(any_diff).then(pl.lit("changed")).otherwise(pl.lit("same")))
        both = both.with_columns(status.alias("__status"), changed_cols.alias("__changed"))
        if not params.include_unchanged:  # drop them before sorting: a mostly-unchanged comparison is mostly this
            both = both.filter(pl.col("__status") != "same")
        done = both.sort(["__a", "__b"], nulls_last=True, maintain_order=True).collect(engine="streaming")
        n: dict[str, int] = {str(k): int(v) for k, v in done["__status"].value_counts().iter_rows()}
        n["same"] = n.get("same", frame.height - n.get("removed", 0) - n.get("changed", 0))  # every row of A is one of the three

        out_keys = [unique_name(k, set()) for k in params.keys]
        taken = set(out_keys)
        status_name = unique_name("status", taken)
        taken.add(status_name)
        changed_name = unique_name("changed_columns", taken)
        taken.add(changed_name)
        exprs: list[pl.Expr] = []
        for n_, key_name in enumerate(out_keys):
            exprs.append(pl.coalesce(pl.col(f"__kv_a_{n_}"), pl.col(f"__kv_b_{n_}")).alias(key_name))
        exprs += [pl.col("__status").alias(status_name), pl.when(pl.col("__status") == "changed").then(pl.col("__changed")).otherwise(pl.lit("")).alias(changed_name)]
        for j, c in enumerate(cols):
            first = unique_name(c, taken)
            taken.add(first)
            second = unique_name(f"{c}_other", taken)
            taken.add(second)
            exprs += [pl.col(f"__v_a_{j}").alias(first), pl.col(f"__v_b_{j}").alias(second)]
        warns.append(Warning_(code="comparison_summary", severity="info", location="",
                              message=f"added {n.get('added', 0)}, removed {n.get('removed', 0)}, "
                                      f"changed {n.get('changed', 0)}, same {n.get('same', 0)}"))
        return OpOutput(done.select(exprs), warns)


