"""map_values: replace or translate the values of a column using a mapping table (code -> name, old -> new).

The second table is `Operation.extra_targets[0]` (a data table or a sheet range): one column of keys, one of values.
Unlike a `join` it never changes the number of rows and never adds the other table's columns; the result is a
column of this table (a new one, or the same one replaced)."""
from __future__ import annotations

from typing import Any, Literal

import polars as pl
from gridora_contracts.models import Warning_
from pydantic import Field

from ..conversions import number_to_text
from ..errors import DataOpsError, pointer, verr
from ..ops_common import coerce_scalar, text_key, unique_name
from ..spec import OperationSpec, OpOutput, ParamsModel, PlanEnv, RewriteParams

MAX_MAPPING_ROWS = 2_000_000


class MapValuesParams(RewriteParams):
    has_header: bool = Field(True, json_schema_extra={"x-gridora-order": 0})
    column: str = Field(json_schema_extra={"x-gridora-column": True, "x-gridora-order": 1})
    lookup_key: str = Field(json_schema_extra={
        "x-gridora-column": True, "x-gridora-column-of": "extra_targets/0", "x-gridora-order": 2})
    lookup_value: str = Field(json_schema_extra={
        "x-gridora-column": True, "x-gridora-column-of": "extra_targets/0", "x-gridora-order": 3})
    output: Literal["new_column", "replace"] = "new_column"
    output_name: str = Field("mapped", min_length=1, max_length=200)
    # what a value with no match becomes
    unmatched: Literal["keep", "empty", "constant"] = "keep"
    unmatched_value: bool | float | str | None = None
    # a key that appears twice in the mapping table
    duplicates: Literal["error", "first", "last"] = "error"
    trim: bool = False
    case_sensitive: bool = True
    ignore_variants: bool = Field(False, json_schema_extra={"x-gridora-persian-option": True})


def _family(dtype: pl.DataType) -> str:
    if dtype.is_numeric():
        return "number"
    if dtype == pl.String:
        return "text"
    return str(dtype)


class MapValuesOp(OperationSpec):
    type = "map_values"
    category = "calculate"
    destructive = False  # new_column adds; replace is undoable like every sheet rewrite
    extra_inputs = 1
    Params = MapValuesParams

    def validate_static(self, params: ParamsModel):  # type: ignore[no-untyped-def]
        assert isinstance(params, MapValuesParams)
        if params.unmatched == "constant" and params.unmatched_value is None:
            return [verr("invalid_param", pointer("params", "unmatched_value"), "a value for the unmatched cells is required")]
        if params.unmatched != "constant" and params.unmatched_value is not None:
            return [verr("invalid_param", pointer("params", "unmatched_value"), "only goes with unmatched = constant")]
        return []

    def plan(self, frame: pl.DataFrame, params: ParamsModel, env: PlanEnv) -> OpOutput:
        assert isinstance(params, MapValuesParams)
        if not env.extra_frames:
            raise DataOpsError("invalid_param", "the mapping table is missing", path=pointer("extra_targets"))
        table = env.extra_frames[0]
        for name, ptr in ((params.lookup_key, "lookup_key"), (params.lookup_value, "lookup_value")):
            if name not in table.columns:
                raise DataOpsError("unknown_column", f"the mapping table has no column '{name}'", path=pointer("params", ptr))
        if table.height > MAX_MAPPING_ROWS:
            raise DataOpsError("invalid_param", f"the mapping table has more than {MAX_MAPPING_ROWS} rows", path=pointer("extra_targets"))
        src_dt, key_dt, val_dt = frame.schema[params.column], table.schema[params.lookup_key], table.schema[params.lookup_value]
        if _family(src_dt) != _family(key_dt):
            raise DataOpsError("type_mismatch", f"'{params.column}' ({src_dt}) cannot be matched with the keys ({key_dt})",
                               path=pointer("params", "lookup_key"), hint="convert one of them with change_type first")

        opts = {"trim": params.trim, "case_sensitive": params.case_sensitive, "ignore_variants": params.ignore_variants}
        numeric_keys = _family(key_dt) == "number"

        def norm(e: pl.Expr) -> pl.Expr:
            e = e.cast(pl.Float64) if numeric_keys else e
            return text_key(e, **opts) if _family(src_dt) == "text" else e

        mapping = (table.select(norm(pl.col(params.lookup_key)).alias("__k"), pl.col(params.lookup_value).alias("__v"))
                   .filter(pl.col("__k").is_not_null()))  # an empty key never matches
        warns: list[Warning_] = []
        dup = mapping.height - mapping.select(pl.col("__k").n_unique()).item()
        if dup:
            if params.duplicates == "error":
                raise DataOpsError("invalid_param", f"{dup} key(s) appear more than once in the mapping table",
                                   path=pointer("params", "lookup_key"), hint="choose 'first' or 'last', or clean the table")
            mapping = mapping.unique(subset=["__k"], keep=params.duplicates, maintain_order=True)
            warns.append(Warning_(code="mapping_duplicate_keys", severity="info", location=params.lookup_key,
                                  message=f"{dup} repeated key(s) in the mapping table: the {params.duplicates} one was used"))

        # the result type: a text column stays text (numbers are written as text); otherwise the mapped values' type
        out_dt: Any = pl.String if (params.output == "replace" and params.unmatched == "keep" and src_dt == pl.String) else val_dt
        value = pl.col("__v")
        if out_dt == pl.String and val_dt != pl.String:
            value = number_to_text(value) if val_dt.is_numeric() else value.cast(pl.String)
        if params.unmatched == "keep":
            if _family(out_dt) != _family(src_dt):
                raise DataOpsError("type_mismatch", f"the mapped values ({val_dt}) do not fit '{params.column}' ({src_dt})",
                                   path=pointer("params", "unmatched"), hint="use unmatched = empty or constant, or a new column")
            if out_dt != src_dt and out_dt.is_numeric() and src_dt.is_numeric():
                out_dt = pl.Float64

        left = frame.with_row_index("__row").with_columns(
            norm(pl.col(params.column)).alias("__k"))
        joined = left.join(mapping.select("__k", value.cast(out_dt).alias("__v")), on="__k", how="left", maintain_order="left")
        # a source value that is empty has nothing to look up: it is not an unmatched value
        unmatched_n = int((joined["__k"].is_not_null() & joined["__v"].is_null()).sum())
        if params.unmatched == "keep":
            result = pl.when(pl.col("__v").is_not_null()).then(pl.col("__v")).otherwise(pl.col(params.column).cast(out_dt))
        elif params.unmatched == "constant":
            const = coerce_scalar(params.unmatched_value, out_dt, pointer("params", "unmatched_value"))
            result = pl.when(pl.col("__k").is_not_null()).then(pl.col("__v").fill_null(pl.lit(const, dtype=out_dt))).otherwise(None)
        else:
            result = pl.col("__v")
        name = params.column if params.output == "replace" else unique_name(params.output_name, set(frame.columns))
        joined = joined.with_columns(result.alias("__out"))
        if params.output == "replace":
            out = joined.with_columns(pl.col("__out").alias(name)).sort("__row").select(frame.columns)
        else:
            out = joined.sort("__row").select([*frame.columns, pl.col("__out").alias(name)])
        if unmatched_n:
            warns.append(Warning_(code="values_unmatched", severity="warn", location=params.column,
                                  message=f"{unmatched_n} value(s) have no match in the mapping table"))
        return OpOutput(out, warns)
