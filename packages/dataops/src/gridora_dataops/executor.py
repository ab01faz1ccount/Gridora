"""DataOpsExecutor: implements the contract's OperationExecutor (M0: sheet-range path, no operations yet)."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Optional

import polars as pl
from gridora_contracts.models import (
    Affected,
    ChartData,
    ChartProfile,
    ChartSpec,
    DataTableTarget,
    Operation,
    OperationDescriptor,
    OperationResult,
    Pipeline,
    PreviewResult,
    SheetRangeTarget,
    SuggestionRequest,
    SuggestionResult,
    TableVersionDelta,
    Target,
    Tool,
    ValidationError,
    Warning_,
)
from gridora_contracts.protocols import ExecContext
from pydantic import ValidationError as PydanticValidationError

from .catalog import catalog
from .effects import EffectSummary, compute_effect
from .errors import DataOpsError, pointer, verr
from .registry import OperationRegistry, default_registry
from .schema import column_refs
from .spec import OperationSpec, ParamsModel, PlanEnv
from .tables.bridge import infer_table_frame
from .tables.store import ParquetTableStore
from .targets import SheetFrame, commit_sheet_frame, load_sheet_frame

DEFAULT_HANDOFF_MAX_BYTES = 512 * 1024 * 1024  # above this, a pipeline falls back to re-reading between steps
DEFAULT_MAX_PATCH_CELLS = 200_000  # Phase 2 decision A2-Q5; configurable via create_executor(config)


def _json_value(x: Any) -> Any:
    return x.isoformat() if hasattr(x, "isoformat") else x


@dataclass
class _TableRef:
    store: ParquetTableStore
    owner: str
    table_id: str
    version: int
    assumed: bool  # the target did not say which version; the highest existing one was used


@dataclass
class _Source:
    frame: pl.DataFrame
    names: list[str]
    has_header: bool
    sheet: SheetFrame | None = None
    table: _TableRef | None = None


class DataOpsExecutor:
    def __init__(self, registry: OperationRegistry | None = None, *, max_patch_cells: int = DEFAULT_MAX_PATCH_CELLS,
                 columnar: bool = True, pipeline_handoff: bool = True,
                 handoff_max_bytes: int = DEFAULT_HANDOFF_MAX_BYTES) -> None:
        self.registry = registry if registry is not None else default_registry()
        self.max_patch_cells = max_patch_cells
        self.columnar = columnar  # False forces the row-major sheet path (tests, benchmarks)
        self.pipeline_handoff = pipeline_handoff  # keep planned frames in memory between pipeline steps
        self.handoff_max_bytes = handoff_max_bytes

    # ------------------------------------------------------------ describe
    def describe_all(self) -> list[OperationDescriptor]:
        return [s.descriptor() for s in self.registry.all()]

    # ------------------------------------------------------------ helpers
    def _resolve(self, op: Operation) -> tuple[OperationSpec | None, ParamsModel | None, list[ValidationError]]:
        spec = self.registry.get(op.type)
        if spec is None:
            return None, None, [verr("unknown_operation", pointer("type"), f"unknown operation '{op.type}'")]
        errs: list[ValidationError] = []
        if op.target.kind not in spec.targets:
            errs.append(verr("unsupported_target", pointer("target", "kind"),
                             f"'{op.type}' does not support target '{op.target.kind}'"))
        raw = dict(op.params)
        if op.schema_version < spec.schema_version:
            raw = spec.migrate(raw, op.schema_version)
        elif op.schema_version > spec.schema_version:
            errs.append(verr("invalid_param", pointer("schema_version"), "params schema_version is newer than supported"))
        try:
            params = spec.Params.model_validate(raw)
        except PydanticValidationError as e:
            for d in e.errors():
                code = "unknown_param" if d["type"] == "extra_forbidden" else "invalid_param"
                errs.append(verr(code, pointer("params", *d["loc"]), d["msg"]))
            return spec, None, errs
        errs.extend(spec.validate_static(params))
        return spec, params, errs

    def _check_columns(self, spec: OperationSpec, params: ParamsModel, names: list[str],
                       extra_names: Optional[list[list[str]]] = None) -> list[ValidationError]:
        schema = spec.descriptor().params_schema
        out = []
        for ptr, col, column_of in column_refs(schema, params.model_dump(mode="json")):
            pool: Optional[list[str]] = names
            if column_of.startswith("extra_targets/"):
                i = int(column_of.split("/")[1])
                pool = (extra_names or [])[i] if i < len(extra_names or []) else None
            if pool is not None and col not in pool:
                out.append(verr("unknown_column", ptr, f"column '{col}' does not exist", hint="; ".join(pool[:20])))
        return out

    def _load_target(self, target: Target, ctx: ExecContext, *, has_header: bool = True, allow_formulas: bool = False,
                     lenient: bool | frozenset[str] = False) -> _Source:
        if isinstance(target, SheetRangeTarget):
            sf = load_sheet_frame(ctx, target.range, has_header, allow_formulas=allow_formulas, lenient=lenient,
                                  columnar=self.columnar)
            return _Source(sf.frame, sf.names, sf.has_header, sheet=sf)
        assert isinstance(target, DataTableTarget)
        store = self._store(ctx)
        wanted: Optional[int] = target.version
        frame, version = store.read_frame(ctx.user_id, target.table_id, wanted)
        return _Source(frame, list(frame.columns), True,
                       table=_TableRef(store, ctx.user_id, target.table_id, version, assumed=wanted is None))

    def _load_extras(self, spec: OperationSpec, op: Operation, ctx: ExecContext) -> list[_Source]:
        if len(op.extra_targets) != spec.extra_inputs:
            raise DataOpsError("invalid_param", f"'{op.type}' needs {spec.extra_inputs} extra target(s)",
                               path=pointer("extra_targets"))
        out: list[_Source] = []
        for i, t in enumerate(op.extra_targets):
            try:
                out.append(self._load_target(t, ctx, allow_formulas=True, lenient=True))
            except DataOpsError as e:  # point at the extra target, not at the primary one
                raise DataOpsError(e.code, e.message, errors=[
                    verr(x.code, x.path.replace("/target", pointer("extra_targets", i), 1) if x.path.startswith("/target") else x.path,
                         x.message, x.hint) for x in e.errors]) from None
        return out

    @staticmethod
    def _store(ctx: ExecContext) -> ParquetTableStore:
        try:
            store = ctx.table_store()
        except NotImplementedError:
            store = None
        if not isinstance(store, ParquetTableStore):
            raise DataOpsError("not_implemented", "no dataops table store is available in this context")
        return store

    def _load(self, spec: OperationSpec, params: ParamsModel, op: Operation, ctx: ExecContext) -> _Source:
        allow = (not spec.rewrites_cells) or getattr(params, "formulas", None) == "convert_to_values"
        # change_type exists to fix columns that mix text and numbers, so that column may be mixed
        fixing = frozenset({params.column}) if op.type == "change_type" and hasattr(params, "column") else False
        return self._load_target(op.target, ctx, has_header=spec.has_header(params), allow_formulas=allow, lenient=fixing)

    def _plan_from(self, spec: OperationSpec, params: ParamsModel, src: _Source,
                   extras: list[_Source]) -> tuple[pl.DataFrame, list[Warning_]]:
        errs = self._check_columns(spec, params, src.names, [e.names for e in extras])
        if errs:
            raise DataOpsError("validation_failed", "operation parameters are invalid", errors=errs)
        out = spec.plan(src.frame, params, PlanEnv(has_header=src.has_header, column_names=src.names,
                                                   extra_frames=[e.frame for e in extras]))
        warnings = list(out.warnings)
        if src.table is not None and src.table.assumed and len(src.table.store.versions(src.table.owner, src.table.table_id)) > 1:
            warnings.append(Warning_(code="table_version_assumed", severity="warn", location=src.table.table_id,
                                     message=f"the target named no version; the highest ({src.table.version}) was used"))
        return out.frame, warnings

    def _plan(self, op: Operation, ctx: ExecContext) -> tuple[OperationSpec, _Source, pl.DataFrame, list[Warning_]]:
        spec, params, errs = self._resolve(op)
        if errs or spec is None or params is None:
            raise DataOpsError("validation_failed", "operation parameters are invalid", errors=errs)
        src = self._load(spec, params, op, ctx)
        extras = self._load_extras(spec, op, ctx)
        frame, warnings = self._plan_from(spec, params, src, extras)
        return spec, src, frame, warnings

    # ------------------------------------------------------------ contract
    def validate(self, op: Operation, ctx: ExecContext | None = None) -> list[ValidationError]:
        spec, params, errs = self._resolve(op)
        if errs or spec is None or params is None or ctx is None:
            return errs
        try:
            src = self._load(spec, params, op, ctx)
            extras = self._load_extras(spec, op, ctx)
        except DataOpsError as e:
            return e.errors
        return self._check_columns(spec, params, src.names, [x.names for x in extras])

    def preview(self, op: Operation, ctx: ExecContext, limit: int) -> PreviewResult:
        """Never mutates: no write_range, no store writes. Raises DataOpsError(validation_failed) on bad input."""
        return self.preview_with_effect(op, ctx, limit)[0]

    def preview_with_effect(self, op: Operation, ctx: ExecContext, limit: int) -> tuple[PreviewResult, EffectSummary]:
        """The preview plus exact numbers about what applying would do (rows removed, formulas converted, new table...).
        One plan, one extra comparison pass. `PreviewResult` has no field for the numbers (see INTEGRATION.md)."""
        spec, src, frame, warnings = self._plan(op, ctx)
        if not spec.supports_preview:
            raise DataOpsError("not_implemented", f"'{op.type}' has no preview")
        head = frame.head(max(limit, 0))
        preview = PreviewResult(columns=list(frame.columns),
                                rows=[[_json_value(x) for x in r] for r in head.iter_rows()],
                                total_rows=frame.height, warnings=warnings)
        new_table = spec.creates_table or (src.sheet is not None and spec.sheet_output == "new_table")
        formulas = src.sheet.formula_cells if (src.sheet is not None and not new_table) else 0
        return preview, compute_effect(src.frame, frame, destructive=spec.destructive, new_table=new_table,
                                       formulas_converted=formulas)

    def apply(self, op: Operation, ctx: ExecContext) -> OperationResult:
        try:
            spec, src, frame, warnings = self._plan(op, ctx)
            return self._commit_frame(spec, frame, warnings, ctx, table=src.table, sheet=src.sheet)
        except DataOpsError as e:
            return OperationResult(status="error", errors=e.errors)

    def _commit_frame(self, spec: OperationSpec, frame: pl.DataFrame, warnings: list[Warning_], ctx: ExecContext, *,
                      table: Optional[_TableRef], sheet: Optional[SheetFrame]) -> OperationResult:
        """Write an already planned result: a new table, a new version of the table, or the sheet range. Raises
        DataOpsError. Shared by `apply` and by the in-memory hand-off of pipelines."""
        affected = Affected(rows=frame.height, cells=frame.height * frame.width)
        if spec.creates_table or (sheet is not None and spec.sheet_output == "new_table"):
            store = self._store(ctx)  # the source is never modified; the result is a NEW table
            name = catalog("fa").get(f"ops.{spec.type}.label", spec.type)
            dt = store.create_table(ctx.user_id, ctx.workspace_id, name, infer_table_frame(frame))
            return OperationResult(status="ok", warnings=warnings, output=DataTableTarget(table_id=dt.id), affected=affected,
                                   delta=TableVersionDelta(table_id=dt.id, from_version=0, to_version=1))
        if table is not None:  # in-place on a data table: a new immutable version
            dt = table.store.write_version(table.owner, table.table_id, frame, parent=table.version)
            return OperationResult(status="ok", warnings=warnings, affected=affected,
                                   delta=TableVersionDelta(table_id=table.table_id, from_version=table.version,
                                                           to_version=dt.version))
        assert sheet is not None
        delta, cells = commit_sheet_frame(ctx, sheet, frame, max_cells=self.max_patch_cells, columnar=self.columnar)
        return OperationResult(status="ok", affected=Affected(cells=cells, rows=frame.height), delta=delta,
                               warnings=warnings)

    def run_pipeline(self, p: Pipeline, target: Target, ctx: ExecContext) -> list[OperationResult]:
        from .pipeline import run_pipeline

        return run_pipeline(self, p, target, ctx)

    def chart_data(self, spec: ChartSpec, ctx: ExecContext) -> ChartData:
        """Plain values for the web app (no ECharts types). A sheet source is read with its first row as header."""
        from .charts import build_chart_data

        src = self._load_target(spec.source, ctx, has_header=True, allow_formulas=True, lenient=True)
        return build_chart_data(spec, src.frame)

    def chart_profile(self, source: Target, ctx: ExecContext) -> ChartProfile:
        """Column facts and suggested charts for the Chart Builder (ChartProfiler extension, contract 0.7.0)."""
        from .charts.profile import profile_frame

        src = self._load_target(source, ctx, has_header=True, allow_formulas=True, lenient=True)
        return profile_frame(src.frame)

    def suggest(self, req: SuggestionRequest, ctx: ExecContext) -> SuggestionResult:
        """Rule based suggestions (contract 0.9.0, Suggester extension). Every suggestion is checked against the real
        operation first: params that would not validate, or an operation that would change nothing, are not shown."""
        from gridora_contracts.models import SuggestionResult

        from .suggest import suggest_frame

        src = self._load_target(req.source, ctx, has_header=True, allow_formulas=True, lenient=True)
        found, rows, sampled = suggest_frame(src.frame, req.columns, max(req.limit * 2, 6))
        kept = []
        for sg in found:
            op = Operation(type=sg.operation, target=req.source, params=dict(sg.params))
            if self.validate(op, ctx):
                continue
            try:
                effect = self.preview_with_effect(op, ctx, 1)[1]
            except DataOpsError:
                effect = None  # e.g. formulas in the range: the operation panel explains it, so the hint stays
            if effect is not None and effect.no_change:
                continue
            kept.append(sg)
            if len(kept) >= req.limit:
                break
        return SuggestionResult(rows=rows, sampled=sampled, suggestions=kept)

    def validate_tool(self, tool: Tool, target: Target, ctx: ExecContext | None = None) -> list[ValidationError]:
        from .tools import validate_tool

        return validate_tool(self, tool, target, ctx)

    def bind_tool(self, tool: Tool, inputs: dict[str, Any]) -> Pipeline:
        from .tools import bind_tool

        return bind_tool(tool, inputs)


def create_executor(config: Mapping[str, Any]) -> DataOpsExecutor:
    return DataOpsExecutor(max_patch_cells=int(config.get("max_patch_cells", DEFAULT_MAX_PATCH_CELLS)),
                           columnar=bool(config.get("columnar_sheets", True)),
                           pipeline_handoff=bool(config.get("pipeline_handoff", True)),
                           handoff_max_bytes=int(config.get("handoff_max_bytes", DEFAULT_HANDOFF_MAX_BYTES)))
