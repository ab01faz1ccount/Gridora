"""Shared data contracts for Gridora (normative; mirrors docs/DATA_MODEL.md).

Owned by the maintainer. Other agents must not edit this file; propose changes via a
CONTRACT_CHANGE note in the PR description.

Conventions: rows/cols are 0-based ints; IDs are UUID strings; timestamps are ISO-8601 UTC.
"""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = 1
CONTRACT_VERSION = "0.30.0"
MAX_WINDOW_ROWS = 1000  # decided in Phase 2 review (configurable lower by the API)
MAX_WINDOW_COLS = 100


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- cells ----
class NumValue(_Base):
    k: Literal["num"] = "num"
    n: float


class StrValue(_Base):
    k: Literal["str"] = "str"
    s: str


class BoolValue(_Base):
    k: Literal["bool"] = "bool"
    b: bool


class ErrValue(_Base):
    k: Literal["err"] = "err"
    e: Literal["#DIV/0!", "#N/A", "#NAME?", "#NULL!", "#NUM!", "#REF!", "#VALUE!",
               "#SPILL!", "#CALC!", "#GETTING_DATA"]


class DateValue(_Base):
    k: Literal["date"] = "date"
    iso: str  # display convenience; engine stores serial numbers internally


CellValue = Annotated[
    Union[NumValue, StrValue, BoolValue, ErrValue, DateValue], Field(discriminator="k")
]


class Cell(_Base):
    r: int = Field(ge=0)
    c: int = Field(ge=0)
    v: Optional[CellValue] = None
    f: Optional[str] = None  # formula text, e.g. "=SUM(A1:A10)"
    s: Optional[int] = None  # style id
    t: Optional[str] = None  # number-format id/hint
    d: Optional[str] = None  # text as the number format shows it (numbers with a non-General format only)


class CellEdit(_Base):
    r: int = Field(ge=0)
    c: int = Field(ge=0)
    value: Optional[CellValue] = None
    formula: Optional[str] = None  # exactly one of value/formula, or neither to clear


class Range(_Base):
    sheet_id: str
    r0: int = Field(ge=0)
    c0: int = Field(ge=0)
    r1: int = Field(ge=0)  # inclusive
    c1: int = Field(ge=0)  # inclusive


class Window(_Base):
    row0: int = Field(ge=0)
    col0: int = Field(ge=0)
    rows: int = Field(ge=1, le=MAX_WINDOW_ROWS)
    cols: int = Field(ge=1, le=MAX_WINDOW_COLS)


class CellWindow(_Base):
    sheet_id: str
    row0: int
    col0: int
    rows: int
    cols: int
    cells: list[Cell]  # non-empty cells only


# ------------------------------------------------------------- workbook ----
class Frozen(_Base):
    rows: int = 0
    cols: int = 0


class FrozenRequest(_Base):
    rows: int = Field(ge=0, le=100)
    cols: int = Field(ge=0, le=26)


class SheetMeta(_Base):
    id: str
    name: str
    index: int
    visible: Literal["visible", "hidden", "very_hidden"] = "visible"
    row_count: int
    col_count: int
    frozen: Optional[Frozen] = None
    rtl: bool = False  # right-to-left sheet view (Persian-first UI)


class DefinedName(_Base):
    name: str
    scope: str  # "workbook" or a sheet_id
    ref: str


class CompatItem(_Base):
    code: str  # stable registry code, e.g. "xlsx.pivot_table"
    status: Literal["supported", "partial", "unsupported"]
    preserved: bool
    editable: bool
    message: str
    location: Optional[str] = None


class CompatSummary(_Base):
    supported: int = 0
    partial: int = 0
    unsupported: int = 0


class CompatibilityReport(_Base):
    source: Literal["import", "export"]
    generated_at: datetime
    items: list[CompatItem]
    summary: CompatSummary


class Workbook(_Base):
    schema_version: int = SCHEMA_VERSION
    id: str
    file_id: str
    name: str
    sheets: list[SheetMeta]
    defined_names: list[DefinedName] = []
    date_system: Literal["1900", "1904"] = "1900"
    compat: Optional[CompatibilityReport] = None
    calendar: Literal["jalali", "gregorian", "hijri"] = "jalali"  # v0.6.0 (ADR-016): how date functions read/write dates
    workspace_id: Optional[str] = None  # v0.7.0: set by the API (tables, tools and exports live in the workspace)


class DateColumn(_Base):
    """v0.6.0: a column that holds dates (real dates or date-looking text). Detection only; nothing is converted."""

    col: int
    kind: Literal["serial", "text"]
    calendar: Literal["jalali", "gregorian", "hijri"]  # calendar the text is written in; "gregorian" for serials
    header_row: bool
    dates: int
    total: int


class DateColumns(_Base):
    sheet_id: str
    columns: list[DateColumn]


class ExportRequest(_Base):
    """v0.6.1: POST /workbooks/{id}/export. csv needs sheet_id (one sheet per file)."""

    format: Literal["xlsx", "csv"]
    sheet_id: Optional[str] = None


class SetCalendarRequest(_Base):
    calendar: Literal["jalali", "gregorian", "hijri"]


# ---------------------------------------------------------- data tables ----
DType = Literal["int64", "float64", "bool", "string", "date", "datetime", "decimal"]


class Column(_Base):
    name: str
    dtype: DType
    nullable: bool = True
    display_format: Optional[str] = None


class TableSource(_Base):
    kind: Literal["sheet_range"] = "sheet_range"
    workbook_id: str
    range: Range
    link: Literal["snapshot", "refreshable"] = "snapshot"


class DataTable(_Base):
    schema_version: int = SCHEMA_VERSION
    id: str
    workspace_id: str
    name: str
    version: int = Field(ge=1)
    columns: list[Column]
    row_count: int
    source: Optional[TableSource] = None


# ----------------------------------------------------------- workspaces ----
class Workspace(_Base):
    id: str
    owner_id: str
    name: str
    created_at: datetime


class FileRecord(_Base):
    id: str
    workspace_id: str
    owner_id: str
    kind: Literal["workbook", "table", "original", "export"]  # "export": v0.6.1
    display_name: str
    size_bytes: int
    sha256: str
    created_at: datetime
    parent_id: Optional[str] = None  # version chain; originals are immutable
    # NOTE: no filesystem path field exists, by design (SECURITY_MODEL).


MAX_UPLOAD_BYTES = 100 * 1024 * 1024  # owner decision: 100 MB


# ----------------------------------------------------------- validation ----
class ValidationError(_Base):
    code: str
    path: str  # JSON pointer relative to the ROOT of the Operation, e.g. "/params/column"
    message: str
    hint: Optional[str] = None


class Warning_(_Base):
    code: str
    severity: Literal["info", "warn"]
    message: str
    location: Optional[str] = None
    # v0.12.0: numbers/words the screen needs to say it in its own language ({left}, {rows}, {option}, ...)
    params: dict[str, Union[str, int, bool]] = Field(default_factory=dict)


class CreateTableRequest(_Base):
    """v0.6.2: POST /workspaces/{id}/tables. Small tables only (rows are capped by apps/api);
    larger data comes from a sheet range or a file."""

    name: str = Field(min_length=1, max_length=255)
    columns: list[Column] = Field(min_length=1)
    rows: list[list[Any]] = []


class FromRangeRequest(_Base):
    """v0.6.2: POST /tables/from-range. preview=true stores nothing and answers TablePreview."""

    workbook_id: str
    range: Range
    header_row: bool = True
    dtype_overrides: Optional[dict[str, str]] = None
    preview: bool = False
    name: Optional[str] = Field(default=None, max_length=255)


class ToSheetRequest(_Base):
    """v0.6.3: POST /tables/{id}/to-sheet. Writes header + rows with the top-left at (row, col);
    refuses to overwrite non-empty cells. One undoable history entry on the workbook."""

    workbook_id: str
    sheet_id: str
    row: int = Field(default=0, ge=0)
    col: int = Field(default=0, ge=0)
    base_seq: Optional[int] = None


class TablePreview(_Base):
    columns: list[Column]
    rows: list[list[Any]]
    row_count: int
    warnings: list[Warning_] = []


class TableRows(_Base):
    table_id: str
    version: int
    columns: list[Column]
    row_count: int
    offset: int
    rows: list[list[Any]]


# ----------------------------------------------------------- operations ----
class SheetRangeTarget(_Base):
    kind: Literal["sheet_range"] = "sheet_range"
    range: Range


class DataTableTarget(_Base):
    kind: Literal["data_table"] = "data_table"
    table_id: str
    # v0.4.0: apps/api fills this with the CURRENT version pointer (it changes on undo/redo).
    # None = "latest existing version" (only safe when no undo has happened).
    version: Optional[int] = Field(default=None, ge=1)


Target = Annotated[Union[SheetRangeTarget, DataTableTarget], Field(discriminator="kind")]


class Operation(_Base):
    id: Optional[str] = None
    type: str  # key in the operation registry
    schema_version: int = SCHEMA_VERSION
    target: Target
    # Additional inputs (e.g. the right-hand table of a join). The API verifies ownership of
    # every target generically; modules never look ids up in params.
    extra_targets: list[Target] = []
    params: dict[str, Any] = {}


class OperationDescriptor(_Base):
    type: str
    label: str  # Persian-first: label keys resolved via i18n catalog
    category: str
    description: str
    params_schema: dict[str, Any]  # JSON Schema; drives GUI forms
    targets: list[Literal["sheet_range", "data_table"]]
    destructive: bool
    supports_preview: bool
    # v0.8.0 (additive): how the operation fits pipelines and tools.
    extra_inputs: int = 0  # extra targets it needs (join: 1); see PipelineStep.extra_targets
    creates_table: bool = False  # the result is always a NEW data table (the source is never changed)
    sheet_output: Literal["in_place", "new_table"] = "in_place"  # on a sheet range: write back, or a new table


class SheetPatch(_Base):
    """v0.5.0 (ADR-016): cells of ANOTHER sheet changed by recalculation of cross-sheet formulas."""

    sheet_id: str
    before: list[Cell]
    after: list[Cell]


BorderLineStyle = Literal["thin", "medium", "thick", "dashed", "dotted", "double", "hair"]


class BorderEdge(_Base):
    """v0.20.0: one side of a cell's border."""

    style: BorderLineStyle
    color: Optional[str] = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")   # None = automatic (black)


class StyleInfo(_Base):
    """Resolved formatting for one style id (Cell.s). Optional engine extension."""

    id: int
    number_format: Optional[str] = None
    bold: bool = False
    italic: bool = False
    underline: bool = False
    strike: bool = False
    font_name: Optional[str] = None
    font_size: Optional[float] = None
    font_color: Optional[str] = None  # "#RRGGBB"
    fill_color: Optional[str] = None  # "#RRGGBB"
    halign: Optional[Literal["left", "center", "right", "justify"]] = None
    wrap: bool = False
    base_id: Optional[int] = None  # derived formats only: the imported format this one was made from
    border_left: Optional[BorderEdge] = None    # v0.20.0
    border_right: Optional[BorderEdge] = None
    border_top: Optional[BorderEdge] = None
    border_bottom: Optional[BorderEdge] = None


class CellPatchDelta(_Base):
    kind: Literal["cell_patch"] = "cell_patch"
    sheet_id: str
    before: list[Cell]
    after: list[Cell]
    others: list[SheetPatch] = Field(default_factory=list)  # v0.5.0; empty unless formulas cross sheets
    # Formats made by this change (Cell.s ids it refers to), so a replay can recreate them.
    styles: list[StyleInfo] = Field(default_factory=list)
    # v0.11.0: merged ranges (r0, c0, r1, c1) this change removed from the sheet; undo puts them back.
    merges_removed: list[tuple[int, int, int, int]] = Field(default_factory=list)
    # v0.17.0: merged ranges this change made; undo takes them away again.
    merges_added: list[tuple[int, int, int, int]] = Field(default_factory=list)
    # v0.27.0: array-formula ranges (r0, c0, r1, c1) this change replaced; undo makes them arrays again.
    arrays_removed: list[tuple[int, int, int, int]] = Field(default_factory=list)
    # v0.30.0: price links / sparklines this change moved with their rows: {name, before, after}.
    sidecars: list[dict[str, Any]] = Field(default_factory=list)


class TableVersionDelta(_Base):
    """from_version == 0 means "the table did not exist" (operation created it);
    undo then removes it from view, redo restores it. restore_version is a pointer swap."""

    kind: Literal["table_version"] = "table_version"
    table_id: str
    from_version: int = Field(ge=0)
    to_version: int = Field(ge=1)


class RangeSnapshotDelta(_Base):
    """v0.4.0 (reserved, ADR-014): a large in-place range write whose before/after contents are
    stored as opaque blobs (engine-defined, versioned, compressed columnar format) instead of
    inline cells. Lifts the 200,000-cell cell_patch cap. Produced only by engines that implement
    BlobStore-backed snapshots; consumers must treat unknown refs as opaque."""

    kind: Literal["range_snapshot"] = "range_snapshot"
    sheet_id: str
    range: Range
    before_ref: str
    after_ref: str
    cell_count: int = Field(ge=0)


class SheetStructureDelta(_Base):
    kind: Literal["sheet_structure"] = "sheet_structure"
    sheet_id: str
    change: dict[str, Any]  # shape defined by the engine module in engine docs; reviewed by the maintainer


class Validation(_Base):
    """v0.15.0: one data-validation rule of a sheet (the drop-down list and friends). Only `list` rules can be made
    in the app; every other kind is kept as the file declares it (`editable` False) and written back unchanged."""

    ranges: list[Range]
    kind: Literal["list", "whole", "decimal", "date", "time", "textLength", "custom"] = "list"
    items: Optional[list[str]] = None        # an inline list ("yes,no,maybe")
    source: Optional[str] = None             # a list read from cells ("$D$1:$D$9")
    operator: Optional[str] = None           # for the numeric kinds (between, greaterThan, ...)
    formula1: Optional[str] = None
    formula2: Optional[str] = None
    allow_blank: bool = True
    show_dropdown: bool = True
    show_error: bool = True
    error_title: Optional[str] = None
    error: Optional[str] = None
    prompt_title: Optional[str] = None
    prompt: Optional[str] = None
    error_style: Literal["stop", "warning", "information"] = "stop"
    editable: bool = True


class ConditionalFormat(_Base):
    """v0.16.0: one conditional-format rule of a sheet. The app makes `cellIs` (greater/less/between/equal ...),
    `containsText`, `duplicateValues` and `uniqueValues` rules with a fill colour, a font colour and bold; every other
    kind (colour scales, data bars, formulas ...) is kept as the file declares it (`editable` False, `raw`)."""

    ranges: list[Range]
    kind: Literal["cellIs", "containsText", "duplicateValues", "uniqueValues", "other"] = "cellIs"
    operator: Optional[str] = None            # cellIs: greaterThan, lessThan, between, equal, notEqual, ...
    formula1: Optional[str] = None            # cellIs: a number or a text (quoted as in a formula)
    formula2: Optional[str] = None            # cellIs between / notBetween
    text: Optional[str] = None                # containsText
    fill_color: Optional[str] = None          # "#RRGGBB"
    font_color: Optional[str] = None          # "#RRGGBB"
    bold: bool = False
    stop_if_true: bool = False
    dxf_id: Optional[int] = None              # the file's own look for the rule; None = made here, written on export
    raw: Optional[str] = None                 # `other` rules: the <cfRule> element as the file has it
    editable: bool = True


class SheetMetaDelta(_Base):
    """v0.15.0: a change to something that belongs to the sheet rather than to cells (its validations; v0.16.0: its
    conditional formats, in `cf_before` / `cf_after`). Undo swaps before and after."""

    kind: Literal["sheet_meta"] = "sheet_meta"
    sheet_id: str
    what: Literal["validations", "conditional_formats", "row_heights"] = "validations"
    before: list[Validation] = Field(default_factory=list)
    after: list[Validation] = Field(default_factory=list)
    cf_before: list[ConditionalFormat] = Field(default_factory=list)   # v0.16.0
    cf_after: list[ConditionalFormat] = Field(default_factory=list)    # v0.16.0
    # v0.18.0 (what = row_heights): the rows' custom heights in points, 0-based row -> height; absent = the default height
    rh_before: dict[int, float] = Field(default_factory=dict)
    rh_after: dict[int, float] = Field(default_factory=dict)


class ValidationList(_Base):
    sheet_id: str
    validations: list[Validation] = Field(default_factory=list)


class SetValidationRequest(_Base):
    """v0.15.0: make `range` a drop-down list (replaces what was there); `validation` None removes it."""

    base_seq: int = Field(ge=0)
    range: Range
    validation: Optional[Validation] = None


MIN_ROW_HEIGHT = 4.0      # points; a row can be made smaller only by hiding it
MAX_ROW_HEIGHT = 409.0    # Excel's limit


class SetRowHeightsRequest(_Base):
    """v0.18.0: give `rows` (0-based) a custom height in points, or the default height again when `height` is null.
    One undoable history entry."""

    base_seq: int = Field(ge=0)
    sheet_id: str = ""
    rows: list[int] = Field(min_length=1, max_length=5000)
    height: Optional[float] = Field(default=None, ge=MIN_ROW_HEIGHT, le=MAX_ROW_HEIGHT)


class ConditionalFormatList(_Base):
    sheet_id: str
    rules: list[ConditionalFormat] = Field(default_factory=list)   # in priority order, first wins on a clash


class SetConditionalFormatRequest(_Base):
    """v0.16.0: put `rule` on `range` (it replaces the rules that app made there); `rule` None takes the editable rules
    off `range`. One undoable history entry."""

    base_seq: int = Field(ge=0)
    range: Range
    rule: Optional[ConditionalFormat] = None


class CellLook(_Base):
    r: int = Field(ge=0)
    c: int = Field(ge=0)
    fill_color: Optional[str] = None
    font_color: Optional[str] = None
    bold: bool = False


class ConditionalLook(_Base):
    """v0.16.0: the looks the rules give to the cells of a window (only cells that get one are listed)."""

    sheet_id: str
    row0: int
    col0: int
    rows: int
    cols: int
    cells: list[CellLook] = Field(default_factory=list)


class PageItemChange(_Base):
    """v0.29.0: the fields of one item that changed (only those)."""

    id: str
    before: dict[str, Any]
    after: dict[str, Any]


class PageItemsDelta(_Base):
    """v0.29.0: a change to the things laid over a sheet (shapes and pictures, text boxes, sparklines). They live
    beside the workbook, not in it: the API applies and undoes this delta itself, engines never see it.
    `removed` / `added` hold (position in the sheet's list, item)."""

    kind: Literal["page_items"] = "page_items"
    sheet_id: str
    what: Literal["shapes", "text_boxes", "sparklines"]
    removed: list[tuple[int, dict[str, Any]]] = Field(default_factory=list)
    added: list[tuple[int, dict[str, Any]]] = Field(default_factory=list)
    changed: list[PageItemChange] = Field(default_factory=list)


Delta = Annotated[
    Union[CellPatchDelta, TableVersionDelta, RangeSnapshotDelta, SheetStructureDelta, SheetMetaDelta, PageItemsDelta],
    Field(discriminator="kind")
]


class Affected(_Base):
    cells: Optional[int] = None
    rows: Optional[int] = None


class OperationResult(_Base):
    status: Literal["ok", "error"]
    affected: Affected = Affected()
    delta: Optional[Delta] = None
    warnings: list[Warning_] = []
    errors: list[ValidationError] = []
    output: Optional[Target] = None  # e.g. a pivot that creates a new table


class PreviewResult(_Base):
    columns: list[str]
    rows: list[list[Any]]  # limited sample of the would-be result
    total_rows: Optional[int] = None
    warnings: list[Warning_] = []


class PipelineStep(_Base):
    type: str
    schema_version: int = SCHEMA_VERSION
    params: dict[str, Any] = {}
    label: Optional[str] = None
    # v0.8.0: extra inputs of a multi-input operation (e.g. the right-hand table of a join), like
    # Operation.extra_targets. `extra_target_inputs` names tool inputs of kind "table" that bind_tool
    # turns into `extra_targets` at run time (a saved tool cannot know the table in advance).
    extra_targets: list[Target] = []
    extra_target_inputs: list[str] = []


class Pipeline(_Base):
    id: Optional[str] = None
    name: str
    input_kind: Literal["sheet_range", "data_table"]
    steps: list[PipelineStep]


class ToolInput(_Base):
    name: str
    kind: Literal["column", "range", "value", "table"]
    label: str
    required: bool = True
    # v0.8.0: used when the run does not supply the input (column and value inputs only)
    default: Optional[Any] = None


class Tool(_Base):
    id: Optional[str] = None
    owner_id: Optional[str] = None
    name: str
    description: str = ""
    pipeline: Pipeline
    inputs: list[ToolInput] = []
    created_at: Optional[datetime] = None
    # v0.8.0: server-managed. A response always carries the current `version` (1 at creation, +1 per update);
    # in a PUT body it is the version the client edited: another number gives 409 version_conflict, null skips
    # the check. Earlier versions stay readable (GET /tools/{id}/versions).
    version: Optional[int] = None
    updated_at: Optional[datetime] = None


class TableCreatedResult(_Base):
    """v0.8.0: the 200 answer of POST /documents/{id}/operations when the operation makes a NEW table (join,
    group_aggregate, pivot, unpivot, compare_tables, a sheet-range filter ...): the workbook did not change
    and has no history entry; `table` is the table that was added to the workspace."""

    table: DataTable


class TableToolRunRequest(_Base):
    """v0.8.0: POST /tables/{id}/tools/{tool_id}/run (a job). Runs a `data_table` tool on that table: every step
    writes one table version and becomes its own undoable history entry; a failure keeps none of them."""

    inputs: dict[str, Any] = {}
    base_seq: int
    confirm_destructive: bool = False
    tool_version: Optional[int] = None  # run exactly the version that was reviewed; another current version: 409


class ToolRunRequest(_Base):
    """v0.6.5: POST /tools/{id}/run (a job). Only sheet-range pipelines on a workbook for now;
    every step becomes its own undoable history entry."""

    workbook_id: str
    target: Target
    inputs: dict[str, Any] = {}
    base_seq: int
    confirm_destructive: bool = False
    tool_version: Optional[int] = None  # as in TableToolRunRequest


# -------------------------------------------------------------- history ----
class HistoryEntry(_Base):
    id: str
    document_id: str
    seq: int
    operation: Operation
    delta: Delta
    label: str
    created_at: datetime
    undone: bool = False


class TableChangedResult(_Base):
    """v0.6.6: result of undo/redo on a Data Table: the entry and the table at its new version."""

    history_entry: HistoryEntry
    table: DataTable


# --------------------------------------------------------------- charts ----
ChartColumn = Union[str, int]
ChartAggregate = Literal["sum", "avg", "count", "min", "max", "count_distinct", "median"]


ChartType = Literal["bar", "line", "pie", "scatter", "area", "histogram", "boxplot", "heatmap", "treemap", "waterfall"]


class ChartSeries(_Base):
    name: Optional[str] = None
    value_col: ChartColumn
    category_col: Optional[ChartColumn] = None
    aggregate: Optional[ChartAggregate] = None


class ChartFilter(_Base):
    """v0.7.0: one row test; all filters of a chart are AND-ed. Same operators as the `filter` operation."""

    column: ChartColumn
    op: Literal["eq", "ne", "gt", "ge", "lt", "le", "between", "contains", "not_contains",
                "starts_with", "ends_with", "is_empty", "is_not_empty"]
    value: Optional[Union[bool, float, str]] = None
    value2: Optional[Union[bool, float, str]] = None


class ChartSort(_Base):
    """v0.7.0: category order. `value` sorts by the sum of the series values of each category."""

    by: Literal["source", "category", "value"] = "source"
    direction: Literal["asc", "desc"] = "asc"
    order: Optional[list[Union[str, float]]] = None  # manual order: these categories first, the rest after


class ChartLimit(_Base):
    """v0.7.0: keep the top (or bottom) N categories by value; `other` merges the rest into one category."""

    top_n: int = Field(ge=1, le=500)
    end: Literal["top", "bottom"] = "top"
    other: bool = False


class ChartTime(_Base):
    """v0.7.0: how a date category is read and grouped. `granularity` None keeps every date as it is."""

    granularity: Optional[Literal["day", "month", "quarter", "year"]] = None
    calendar: Literal["gregorian", "jalali", "hijri"] = "gregorian"


class ChartOptions(_Base):
    stacked: bool = False  # legacy; `stack` wins when set
    legend: bool = True
    axis_titles: Optional[dict[str, str]] = None
    stack: Optional[Literal["none", "stacked", "percent"]] = None  # v0.7.0
    orientation: Literal["vertical", "horizontal"] = "vertical"  # v0.7.0 (bar)
    labels: Literal["none", "value", "percent"] = "none"  # v0.7.0
    nulls: Literal["gap", "zero"] = "gap"  # v0.7.0: empty values are gaps unless the user asks for zero
    donut: bool = False  # v0.7.0 (pie)
    bins: Optional[int] = Field(default=None, ge=2, le=200)  # v0.7.0 histogram: number of bins (auto when unset)
    bin_width: Optional[float] = Field(default=None, gt=0)  # v0.7.0 histogram: width of a bin (instead of `bins`)
    as_percent: bool = False  # v0.7.0 histogram: percent of values instead of counts
    outliers: bool = True  # v0.7.0 boxplot: draw the points beyond the whiskers
    show_total: bool = False  # v0.7.0 waterfall: add a final bar with the running total
    totals: list[str] = Field(default_factory=list, max_length=50)  # v0.7.0 waterfall: steps (by name) that are totals
    # the person's own statistical type per source column (key = column index); kept with the chart, never changes the data
    column_types: Optional[dict[str, Literal["nominal", "ordinal", "discrete", "continuous", "temporal", "identifier", "boolean"]]] = None


class ChartPlacement(_Base):
    """v0.22.0: a chart drawn on a sheet: the cell of its top-left corner, the distance from that corner and its size, in pixels."""

    sheet_id: str
    r: int = Field(ge=0)
    c: int = Field(ge=0)
    dx: float = Field(default=0, ge=-4000, le=4000)
    dy: float = Field(default=0, ge=-4000, le=4000)
    w: float = Field(default=480, ge=120, le=2000)
    h: float = Field(default=300, ge=80, le=2000)


class ChartSpec(_Base):
    schema_version: int = SCHEMA_VERSION
    id: Optional[str] = None
    document_id: str
    type: ChartType
    title: Optional[str] = None
    source: Target
    series: list[ChartSeries]
    options: ChartOptions = ChartOptions()
    series_by: Optional[ChartColumn] = None  # v0.7.0: one series per value of this column (one `series` entry);
    # heatmap: the column categories (required); treemap: the second level inside each first-level box (optional)
    series_sort: Optional[ChartSort] = None  # v0.7.0: order of those series (heatmap columns)
    series_limit: Optional[ChartLimit] = None  # v0.7.0: keep the top/bottom N of them (heatmap columns; treemap: per parent)
    filters: list[ChartFilter] = Field(default_factory=list, max_length=20)  # v0.7.0
    sort: Optional[ChartSort] = None  # v0.7.0
    limit: Optional[ChartLimit] = None  # v0.7.0
    time: Optional[ChartTime] = None  # v0.7.0
    placement: Optional[ChartPlacement] = None  # v0.22.0: where the chart is drawn on a sheet (None: only in the chart list)
    origin: Optional[str] = Field(default=None, max_length=300)  # v0.23.0: part name of the chart of the opened xlsx this one was
    # made from; that chart is then not drawn again beside it (the file's own copy stays untouched)


class ChartNote(_Base):
    """v0.7.0: something the person should know about what the chart shows (never an error).
    `code` is a stable key the UI translates; `params` fills the text. Codes: rows_excluded, empty_values,
    negative_values, categories_limited, other_merged, sampled, dates_unreadable, extra_series_ignored,
    small_sample, outliers_limited, zero_values, totals_unmatched."""

    code: str
    params: dict[str, Any] = Field(default_factory=dict)


class ChartData(_Base):
    """ECharts-independent dataset; the web app draws it (hand-written SVG)."""

    categories: list[Union[str, float]]
    series: list[dict[str, Any]]  # {"name": str, "values": list[number|None]}
    categories_kind: Optional[Literal["category", "time", "number"]] = None  # v0.7.0
    labels: Optional[list[str]] = None  # v0.7.0: display text per category (e.g. Jalali dates); same length
    notes: list[ChartNote] = Field(default_factory=list)  # v0.7.0
    meta: Optional[dict[str, Any]] = None  # v0.7.0: extra payload of chart types that are not category/value


class ChartColumnProfile(_Base):
    """v0.7.0: cheap facts about one source column, to suggest a chart. Deterministic, never a verdict:
    the person can always choose another role."""

    index: int
    name: str
    kind: Literal["number", "text", "date", "bool", "empty"]
    nulls: int
    distinct: int
    min: Optional[Union[float, str]] = None  # numbers, or ISO dates
    max: Optional[Union[float, str]] = None
    mean: Optional[float] = None
    date_text: Optional[Literal["gregorian", "jalali"]] = None  # a text column whose values read as dates
    looks_like: Optional[Literal["category", "measure", "time", "identifier"]] = None
    # statistical type (a hint the person can override in the editor): what the values ARE, which decides what is
    # sensible to do with them (count, average, bin, compare)
    stat_type: Optional[Literal["nominal", "ordinal", "discrete", "continuous", "temporal", "identifier", "boolean"]] = None
    default_aggregate: Optional[ChartAggregate] = None


class ChartSuggestion(_Base):
    """v0.7.0: a chart that fits the columns, with its mapping already filled in (column indexes).
    `reason` is a stable key the UI translates: time_and_number, category_and_number, two_numbers, ..."""

    type: ChartType
    series: list[ChartSeries]
    time: Optional[ChartTime] = None
    limit: Optional[ChartLimit] = None  # set when the category column has many distinct values
    series_by: Optional[ChartColumn] = None  # heatmap columns / treemap second level
    reason: str


class ChartProfile(_Base):
    rows: int
    columns: list[ChartColumnProfile]
    suggestions: list[ChartSuggestion] = Field(default_factory=list)


class ChartProfileRequest(_Base):
    source: Target


# ------------------------------------------------- suggestions (v0.9.0) ----
class SuggestionRequest(_Base):
    """v0.9.0: look at a source and say which operations would help. `columns` are the names the person selected
    (None = the whole source). Rule based, deterministic, no network, nothing is applied."""

    source: Target
    columns: Optional[list[str]] = None
    limit: int = Field(default=8, ge=1, le=20)


class Suggestion(_Base):
    """One suggested operation with its params already filled in. `rule` is a stable key the UI translates
    (suggest.<rule>.title / .reason); `evidence` holds the numbers the reason sentence needs ({n}, {share}, {d}).
    It never carries cell values (counts only)."""

    rule: str
    operation: str
    params: dict[str, Any]
    columns: list[str] = Field(default_factory=list)
    score: float
    evidence: dict[str, Any] = Field(default_factory=dict)


class SuggestionResult(_Base):
    rows: int
    sampled: bool = False
    suggestions: list[Suggestion] = Field(default_factory=list)


# ------------------------------------------------- formula audit (v0.14.0) ----
class AuditIssue(_Base):
    """A cell that looks like a silent mistake. `kind` is a stable key the UI translates (audit.<kind>);
    `detail` holds short facts for the sentence ({function}, {count}, {neighbour})."""

    kind: str
    sheet_id: str
    r: int
    c: int
    detail: dict[str, Union[str, int]] = Field(default_factory=dict)


class AuditResult(_Base):
    """v0.14.0: what the formula audit of a sheet found. Read only; `scanned` is how many cells were looked at."""

    sheet_id: str
    scanned: int
    issues: list[AuditIssue] = Field(default_factory=list)
    total: int = 0
    truncated: bool = False


# ------------------------------------------------- named versions (v0.13.0) ----
class VersionMark(_Base):
    """v0.13.0: a name for a moment in a document's history ("before cleaning"). `seq` is the history position it
    was made at; `reachable` says whether going back to it is still possible (a change made after undoing past it
    discards that moment)."""

    id: str
    name: str
    seq: int
    created_at: datetime
    reachable: bool = True


class VersionMarkRequest(_Base):
    name: str = Field(min_length=1, max_length=80)


class VersionRestoreRequest(_Base):
    base_seq: int = Field(ge=0)


class CellChange(_Base):
    """One history step that changed a cell: what it held before and after."""

    seq: int
    label: str
    created_at: datetime
    undone: bool = False
    before: Optional[Cell] = None
    after: Optional[Cell] = None


class CellHistory(_Base):
    """v0.13.0: the changes of one cell, newest first. `truncated` when older history was not looked at."""

    sheet_id: str
    r: int
    c: int
    changes: list[CellChange] = Field(default_factory=list)
    truncated: bool = False


# ------------------------------------------------- merged cells (v0.11.0) ----
class MergeList(_Base):
    """v0.11.0: the merged ranges of a sheet (at most `limit` listed; `total` is how many there are)."""

    total: int
    ranges: list[Range] = Field(default_factory=list)


class UnmergePlan(_Base):
    """What unmerging would do: the merges concerned and the cell edits that copy the top-left value into the other
    cells (empty when `fill` is off or the top-left cell is empty)."""

    merges: list[Range] = Field(default_factory=list)
    edits: list[CellEdit] = Field(default_factory=list)


class UnmergeRequest(_Base):
    """v0.11.0: `ranges` None = every merge of the sheet; otherwise the merges that touch these ranges."""

    base_seq: int = Field(ge=0)
    fill: bool = True
    ranges: Optional[list[Range]] = None


class MergeRequest(_Base):
    """v0.17.0: merge `range` into one cell. Only the top-left value is kept; when other cells of the range hold values
    the request is refused (409 `merge.would_clear`) unless `confirm_clear` is true."""

    base_seq: int = Field(ge=0)
    range: Range
    confirm_clear: bool = False


# ------------------------------------------------- cell explanation (v0.10.0) ----
class ExplainRef(_Base):
    """A reference the formula reads. `sheet_id` None = the formula's own sheet. A single cell carries its `value`; a
    range carries counts over (at most) its first 200 cells."""

    sheet_id: Optional[str] = None
    r0: int
    c0: int
    r1: int
    c1: int
    value: Optional[CellValue] = None
    cells: int = 1
    blanks: int = 0
    numbers: int = 0
    texts: int = 0
    errors: int = 0


class ExplainCause(_Base):
    """One likely reason for an error. `kind` is a stable key the UI translates (explain.cause.<kind>); `detail` holds
    short facts for the sentence ({function}, {error}). Rule based: it may be empty when the cause is not recognised."""

    kind: str
    sheet_id: Optional[str] = None
    r: Optional[int] = None
    c: Optional[int] = None
    detail: dict[str, Union[str, int]] = Field(default_factory=dict)


class CellExplanation(_Base):
    """v0.10.0: what a cell holds and, for an error, why. Read only; nothing is evaluated again."""

    sheet_id: str
    r: int
    c: int
    formula: Optional[str] = None
    value: Optional[CellValue] = None
    error: Optional[str] = None
    functions: list[str] = Field(default_factory=list)
    references: list[ExplainRef] = Field(default_factory=list)
    causes: list[ExplainCause] = Field(default_factory=list)


# ------------------------------------------------- columnar range (v0.4.0) ----
ColumnKind = Literal["empty", "num", "str", "bool", "date", "mixed"]


class ColumnarColumn(_Base):
    """One column of a range as plain Python values, without a pydantic object per cell.
    kind "num": float | None; "str": str | None; "bool": bool | None;
    "date": ISO-8601 date/datetime str | None; "empty": all None;
    "mixed": list of Optional[CellValue] dicts (exact fallback, includes error values)."""

    kind: ColumnKind
    values: list[Any]


class ColumnarRange(_Base):
    range: Range
    columns: list[ColumnarColumn]  # exactly (c1 - c0 + 1) columns, each (r1 - r0 + 1) long
    # True if ANY cell has a formula. Columnar access carries values only; callers that care
    # about formulas (all in-place dataops) must then use the row-major read_range instead.
    has_formulas: bool = False


# ------------------------------------------------- styles and layout ----
class SheetLayout(_Base):
    sheet_id: str
    col_widths: dict[int, float] = {}  # only non-default
    row_heights: dict[int, float] = {}
    hidden_cols: list[int] = []
    hidden_rows: list[int] = []
    merges: list[Range] = []


# ------------------------------------------------- share links (v0.19.0) ----
class ShareLink(_Base):
    """A read-only link to a workbook. The secret is shown once, when the link is made; only a hash is kept."""

    id: str
    created_at: datetime
    expires_at: Optional[datetime] = None


class ShareCreated(ShareLink):
    token: str                 # the secret part of the link; the page is /s/<token>
    path: str                  # "/s/<token>"


class CreateShareRequest(_Base):
    expires_in_days: Optional[int] = Field(default=None, ge=1, le=365)   # None: never expires


class SharedWorkbook(_Base):
    """What a person with the link sees: the name and the sheets, nothing about the owner or the file."""

    name: str
    sheets: list[SheetMeta]


# ------------------------------------------------- request / response ----
class User(_Base):
    id: str
    username: str
    role: Literal["user", "admin"]


class AuthResult(_Base):
    user: User
    csrf_token: str  # returned by POST /auth/login and GET /auth/me


class FindMatch(_Base):
    r: int
    c: int


class FindResult(_Base):  # v0.7.0
    matches: list[FindMatch]
    truncated: bool = False  # there are more matches after the last one


class BorderChange(_Base):
    """v0.20.0: borders for the cells of a range, as Excel's border menu does. `all`: every side of every cell;
    `outer`: the outline of the range; `top`/`bottom`/`left`/`right`: that side of the range; `inside`: the lines
    between cells; `none`: take every border off the cells."""

    preset: Literal["all", "outer", "top", "bottom", "left", "right", "inside", "none"]
    style: BorderLineStyle = "thin"
    color: Optional[str] = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")


class FormatChange(_Base):
    """What to change; a field that is not sent stays as it is, null puts the default back."""

    number_format: Optional[str] = Field(default=None, max_length=255)
    bold: Optional[bool] = None
    italic: Optional[bool] = None
    underline: Optional[bool] = None
    strike: Optional[bool] = None
    font_name: Optional[str] = Field(default=None, max_length=64)
    font_size: Optional[float] = Field(default=None, ge=1, le=409)
    font_color: Optional[str] = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
    fill_color: Optional[str] = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
    halign: Optional[Literal["left", "center", "right", "justify"]] = None
    wrap: Optional[bool] = None
    borders: Optional[BorderChange] = None    # v0.20.0


class FormatPart(_Base):
    """v0.26.0: one more range with its own change, done in the same history entry as the request's main one."""

    range: Range
    change: FormatChange


class FormatRequest(_Base):
    base_seq: Optional[int] = None
    range: Range
    change: FormatChange
    # v0.26.0: more ranges (a table's header, every second row, the total row ...) in the same single history entry.
    # They must not overlap each other or `range`; at most 500.
    extra: list[FormatPart] = Field(default_factory=list, max_length=500)


class PasteFormatRequest(_Base):
    """v0.28.0: give `target` the look (every cell's own format, borders included) of `source`, cell by cell in the
    same order; values stay. A target that is an exact multiple of the source size is tiled; otherwise `source`
    is placed at the target's top-left cell. `source` may be on another sheet of the same workbook. One undoable history entry."""

    base_seq: int
    source: Range
    target: Range


class FillRequest(_Base):  # v0.7.0
    base_seq: int
    source: Range  # the cells to continue
    target: Range  # the new cells, against one side of `source`, same columns (down/up) or rows (right/left)


class StructureRequest(_Base):  # v0.8.0
    base_seq: int
    axis: Literal["row", "col"]
    op: Literal["insert", "delete"]
    at: int = Field(ge=0)  # 0-based index of the first row/column inserted before, or deleted
    count: int = Field(ge=1, le=100_000)


class SheetOpRequest(_Base):  # v0.18.0
    """Change the sheet list: one undoable history entry. `sheet_id` is needed by every op but `add`."""

    base_seq: int
    op: Literal["rename", "visible", "move", "add", "delete", "copy"]  # copy: v0.25.0
    sheet_id: Optional[str] = None
    name: Optional[str] = Field(default=None, max_length=64)  # rename, add, copy (empty: "<name> (2)")
    visible: Optional[Literal["visible", "hidden"]] = None  # visible
    to: Optional[int] = Field(default=None, ge=0, le=254)  # move: new 0-based position; add: where to put it (default: last); copy: where (default: right after the source)


class CellEditRequest(_Base):
    base_seq: int  # last history seq the client has seen; mismatch -> 409 version_conflict
    edits: list[CellEdit]


class OperationRequest(_Base):
    base_seq: int
    operation: Operation
    confirm_destructive: bool = False


class SheetCells(_Base):
    sheet_id: str
    cells: list[Cell]


class CellsChangedResult(_Base):
    """Response of PATCH cells / undo / redo / operations on sheets."""

    history_entry: "HistoryEntry"
    sheet_id: str
    cells: list[Cell]  # changed cells INCLUDING recalculated dependents (== delta.after)
    others: list["SheetCells"] = Field(default_factory=list)  # v0.5.0: same, for other sheets (== delta.others[*].after)


# ------------------------------------------------------------------ api ----
class ErrorDetail(_Base):
    code: str  # may carry a module-level stable sub-code (e.g. "zip.ratio_exceeded")
    path: Optional[str] = None
    message: str
    hint: Optional[str] = None


class ApiError(_Base):
    code: str
    message: str
    details: list[ErrorDetail] = []
    request_id: str


class ApiErrorEnvelope(_Base):
    error: ApiError


class Job(_Base):
    id: str
    kind: Literal["import", "export", "operation"]
    status: Literal["queued", "running", "succeeded", "failed"]
    progress: Optional[float] = None
    result_ref: Optional[str] = None
    error: Optional[ApiError] = None


# Stable error codes (contract). Add, never rename.
ERROR_CODES = (
    "bad_request", "validation_failed", "unauthenticated", "forbidden", "not_found",
    "version_conflict", "operation_conflict", "file_too_large", "unsupported_media_type",
    "unsupported_workbook", "import_failed", "rate_limited", "internal_error",
)
CellsChangedResult.model_rebuild()


# ------------------------------------------- charts and pivots in the file (v0.22.0) ----
class ObjectAnchor(_Base):
    """v0.22.0: where an object of the file sits on its sheet. `r0/c0` is the cell of the top-left corner and `dx0/dy0` the
    distance from that cell's corner in pixels. A two-cell anchor also gives the bottom-right cell (`r1/c1/dx1/dy1`); a
    one-cell or absolute anchor gives `w/h` in pixels instead."""

    r0: int = Field(ge=0)
    c0: int = Field(ge=0)
    dx0: float = 0
    dy0: float = 0
    r1: Optional[int] = Field(default=None, ge=0)
    c1: Optional[int] = Field(default=None, ge=0)
    dx1: float = 0
    dy1: float = 0
    w: Optional[float] = None
    h: Optional[float] = None


class ExcelChartSeries(_Base):
    name: Optional[str] = None
    categories: list[Union[str, float, None]] = Field(default_factory=list)
    values: list[Optional[float]] = Field(default_factory=list)
    x_values: Optional[list[Optional[float]]] = None  # scatter
    refs: list[str] = Field(default_factory=list)  # the ranges the series reads, as the file writes them


class ExcelChartSource(_Base):
    """How the chart maps onto a table of the sheet: `range` has the header in its first row; the numbers are column
    offsets inside it."""

    range: Range
    category_col: Optional[int] = None
    value_cols: list[int] = Field(default_factory=list)


class ExcelChart(_Base):
    """v0.22.0: a chart that lives inside the opened xlsx file. It is shown as the file draws it (values read from the
    cells now) and never changed in the file; `source` (when set) lets the app make an editable chart of its own."""

    id: str  # the part name of the chart, e.g. "xl/charts/chart1.xml"
    sheet_id: str
    name: Optional[str] = None
    title: Optional[str] = None
    type: Literal["bar", "line", "pie", "scatter", "area", "other"]
    horizontal: bool = False  # bar charts laid sideways
    stack: Literal["none", "stacked", "percent"] = "none"
    donut: bool = False
    legend: bool = True
    axis_titles: dict[str, str] = Field(default_factory=dict)
    anchor: ObjectAnchor
    series: list[ExcelChartSeries] = Field(default_factory=list)
    source: Optional[ExcelChartSource] = None
    warnings: list[str] = Field(default_factory=list)  # stable keys: combo, secondary_axis, three_d, unsupported_type, cached_values, no_header, rows_orientation, several_sheets


class ExcelPivotValue(_Base):
    field: str
    func: str = "sum"
    name: Optional[str] = None


class ExcelPivot(_Base):
    """v0.22.0: a pivot table of the opened xlsx file. Its cells already read as ordinary cells; this says where it is, what
    it summarises and how it is laid out. The file's own definition is kept and never edited."""

    id: str  # the part name of the pivot table
    sheet_id: str
    name: str
    location: Range
    source_sheet: Optional[str] = None
    source_ref: Optional[str] = None
    source_name: Optional[str] = None  # a named range or table instead of a range
    rows: list[str] = Field(default_factory=list)
    cols: list[str] = Field(default_factory=list)
    filters: list[str] = Field(default_factory=list)
    values: list[ExcelPivotValue] = Field(default_factory=list)
    values_on: Literal["cols", "rows"] = "cols"
    warnings: list[str] = Field(default_factory=list)  # stable keys: named_source, no_source, no_rows_or_values


class SheetObjects(_Base):
    """v0.22.0: the charts and pivot tables the file has on one sheet."""

    sheet_id: str
    charts: list[ExcelChart] = Field(default_factory=list)
    pivots: list[ExcelPivot] = Field(default_factory=list)


# ------------------------------------------------ comments and links the file carries (v0.24.0) ----
class FileComment(_Base):
    """v0.24.0: a comment of the opened xlsx file on one cell (as the file has it; read only)."""

    sheet_id: str
    r: int = Field(ge=0)
    c: int = Field(ge=0)
    author: str = ""
    text: str
    threaded: bool = False  # a conversation (the first message, then the replies) rather than a single note


class FileExtras(_Base):
    """v0.24.0: what the opened xlsx file carries that is shown to the person but not edited."""

    comments: list[FileComment] = Field(default_factory=list)
    external_links: list[str] = Field(default_factory=list)  # the workbooks it links to (never followed)
