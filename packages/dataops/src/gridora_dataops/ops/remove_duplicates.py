"""remove_duplicates: by chosen columns (all columns when none chosen); which row of a group stays is a rule:
first, last, the one with the largest/smallest value of a column, or the most complete one."""
from __future__ import annotations

from typing import Literal

import polars as pl
from pydantic import Field

from ..errors import pointer, verr
from ..persian.chars import variant_fold
from ..spec import OperationSpec, OpOutput, ParamsModel, PlanEnv, RewriteParams


class DedupeParams(RewriteParams):
    has_header: bool = Field(True, description="d", json_schema_extra={"x-gridora-order": 0})
    columns: list[str] = Field(default_factory=list, description="d", json_schema_extra={
        "x-gridora-column": True, "x-gridora-widget": "column-list", "x-gridora-order": 1})
    keep: Literal["first", "last", "max", "min", "most_filled"] = "first"
    # `max` / `min`: keep the row with the largest / smallest value here (an empty value loses; a tie keeps the first)
    by_column: str | None = Field(None, json_schema_extra={"x-gridora-column": True, "x-gridora-order": 2})
    case_sensitive: bool = False
    ignore_variants: bool = Field(False, json_schema_extra={"x-gridora-persian-option": True})


class RemoveDuplicatesOp(OperationSpec):
    type = "remove_duplicates"
    category = "clean"
    destructive = True  # rows disappear: the API asks for confirmation
    Params = DedupeParams

    def validate_static(self, params: ParamsModel):  # type: ignore[no-untyped-def]
        assert isinstance(params, DedupeParams)
        if params.keep in ("max", "min") and not params.by_column:
            return [verr("invalid_param", pointer("params", "by_column"), f"'{params.keep}' needs the column to compare")]
        if params.keep not in ("max", "min") and params.by_column:
            return [verr("invalid_param", pointer("params", "by_column"), "a column to compare only goes with keep max/min")]
        return []

    def plan(self, frame: pl.DataFrame, params: ParamsModel, env: PlanEnv) -> OpOutput:
        assert isinstance(params, DedupeParams)
        cols = params.columns or list(frame.columns)
        keys = []
        for i, c in enumerate(cols):
            e = pl.col(c)
            if frame.schema[c] == pl.String:
                if params.ignore_variants:
                    e = variant_fold(e)
                if not params.case_sensitive:
                    e = e.str.to_lowercase()
            keys.append(e.alias(f"__d{i}"))
        names = [f"__d{i}" for i in range(len(keys))]
        if params.keep in ("first", "last"):
            work = frame.with_columns(keys)
            out = work.unique(subset=names, keep=params.keep, maintain_order=True).select(frame.columns)
            return OpOutput(out)
        # a rule picks the winner of each group on a NARROW table (keys, the value to compare, a row number): sorting
        # the whole table for this tripled the memory of a large one. The winners are then kept in their original order.
        row = "__row"
        if params.keep == "most_filled":
            rank = pl.sum_horizontal([self._filled(frame, c) for c in frame.columns]).alias("__rank")
            order, descending = ["__rank", row], [True, False]
        else:
            assert params.by_column is not None
            rank = pl.col(params.by_column).alias("__rank")
            order, descending = ["__rank", row], [params.keep == "max", False]
        narrow = frame.select([*keys, rank]).with_row_index(row)
        winners = (narrow.sort(order, descending=descending, nulls_last=True, maintain_order=True)
                   .unique(subset=names, keep="first", maintain_order=True).select(row))
        out = frame.with_row_index(row).join(winners, on=row, how="semi", maintain_order="left").drop(row)
        return OpOutput(out)

    @staticmethod
    def _filled(frame: pl.DataFrame, c: str) -> pl.Expr:
        """1 when the cell holds something (blank text is empty), else 0."""
        e = pl.col(c)
        if frame.schema[c] == pl.String:
            return (e.str.strip_chars() != "").fill_null(False).cast(pl.Int32)
        return e.is_not_null().cast(pl.Int32)
