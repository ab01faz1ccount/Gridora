// Shared data contracts for the web app. Mirrors contracts/python/gridora_contracts/models.py.
// Owned by the maintainer — propose changes via a CONTRACT_CHANGE note in the PR.
// Rows/cols are 0-based. IDs are UUID strings. Timestamps are ISO-8601 UTC.

export const SCHEMA_VERSION = 1;
export const CONTRACT_VERSION = "0.30.0";
export const MAX_WINDOW_ROWS = 1000;
export const MAX_WINDOW_COLS = 100;
export const MAX_UPLOAD_BYTES = 100 * 1024 * 1024;

export type CellValue =
  | { k: "num"; n: number }
  | { k: "str"; s: string }
  | { k: "bool"; b: boolean }
  | { k: "err"; e: "#DIV/0!" | "#N/A" | "#NAME?" | "#NULL!" | "#NUM!" | "#REF!" | "#VALUE!" | "#SPILL!" | "#CALC!" | "#GETTING_DATA" }
  | { k: "date"; iso: string };

export interface Cell { r: number; c: number; v?: CellValue; f?: string; s?: number; t?: string; d?: string }
export interface CellEdit { r: number; c: number; value?: CellValue; formula?: string }
export interface Range { sheet_id: string; r0: number; c0: number; r1: number; c1: number }
export interface Window { row0: number; col0: number; rows: number; cols: number }
export interface CellWindow { sheet_id: string; row0: number; col0: number; rows: number; cols: number; cells: Cell[] }

export interface FrozenRequest { rows: number; cols: number }
export interface SheetMeta {
  id: string; name: string; index: number;
  visible: "visible" | "hidden" | "very_hidden";
  row_count: number; col_count: number;
  frozen?: { rows: number; cols: number };
  rtl: boolean;
}
export interface DefinedName { name: string; scope: string; ref: string }

export interface CompatItem {
  code: string; status: "supported" | "partial" | "unsupported";
  preserved: boolean; editable: boolean; message: string; location?: string;
}
export interface CompatibilityReport {
  source: "import" | "export"; generated_at: string; items: CompatItem[];
  summary: { supported: number; partial: number; unsupported: number };
}
export interface Workbook {
  schema_version: number; id: string; file_id: string; name: string;
  sheets: SheetMeta[]; defined_names: DefinedName[];
  date_system: "1900" | "1904"; compat?: CompatibilityReport;
  /** v0.6.0: how date functions read and write dates; default "jalali". */
  calendar?: CalendarMode;
  /** v0.7.0: set by the API (tables live in the workspace). */
  workspace_id?: string;
}
export type CalendarMode = "jalali" | "gregorian" | "hijri";
/** v0.6.0: a column holding dates (detection only; nothing is converted). */
export interface DateColumn { col: number; kind: "serial" | "text"; calendar: CalendarMode; header_row: boolean; dates: number; total: number }
export interface DateColumns { sheet_id: string; columns: DateColumn[] }
/** v0.6.2 */
export interface CreateTableRequest { name: string; columns: Column[]; rows?: unknown[][] }
export interface FromRangeRequest {
  workbook_id: string; range: Range; header_row?: boolean;
  dtype_overrides?: Record<string, string>; preview?: boolean; name?: string;
}
export interface ToSheetRequest { workbook_id: string; sheet_id: string; row?: number; col?: number; base_seq?: number }
export interface TablePreview { columns: Column[]; rows: unknown[][]; row_count: number; warnings: Warning[] }
export interface TableRows { table_id: string; version: number; columns: Column[]; row_count: number; offset: number; rows: unknown[][] }
export interface TableChangedResult { history_entry: HistoryEntry; table: DataTable }
/** v0.8.0: answer of POST /documents/{id}/operations for an operation that makes a NEW table. */
export interface TableCreatedResult { table: DataTable }
export interface TableToolRunRequest { inputs?: Record<string, unknown>; base_seq: number; confirm_destructive?: boolean; tool_version?: number }
export interface ToolRunRequest { workbook_id: string; target: Target; inputs?: Record<string, unknown>; base_seq: number; confirm_destructive?: boolean; tool_version?: number }
export interface ExportRequest { format: "xlsx" | "csv"; sheet_id?: string }
export interface SetCalendarRequest { calendar: CalendarMode }

export type DType = "int64" | "float64" | "bool" | "string" | "date" | "datetime" | "decimal";
export interface Column { name: string; dtype: DType; nullable: boolean; display_format?: string }
export interface TableSource { kind: "sheet_range"; workbook_id: string; range: Range; link: "snapshot" | "refreshable" }
export interface DataTable {
  schema_version: number; id: string; workspace_id: string; name: string; version: number;
  columns: Column[]; row_count: number; source?: TableSource;
}

export interface Workspace { id: string; owner_id: string; name: string; created_at: string }
export interface FileRecord {
  id: string; workspace_id: string; owner_id: string; kind: "workbook" | "table" | "original" | "export";
  display_name: string; size_bytes: number; sha256: string; created_at: string; parent_id?: string;
}

export interface ValidationError { code: string; path: string; message: string; hint?: string }
export interface Warning {
  code: string; severity: "info" | "warn"; message: string; location?: string;
  /** v0.12.0: the numbers and words a translated sentence needs; `option` + `value` name a setting that would help. */
  params?: Record<string, string | number | boolean>;
}

export type Target =
  | { kind: "sheet_range"; range: Range }
  | { kind: "data_table"; table_id: string; version?: number };  // version: current pointer filled by apps/api

export interface Operation {
  id?: string; type: string; schema_version: number; target: Target;
  extra_targets: Target[];   // e.g. right-hand table of a join; API verifies ownership of all targets
  params: Record<string, unknown>;
}
export interface OperationDescriptor {
  type: string; label: string; category: string; description: string;
  params_schema: Record<string, unknown>; targets: ("sheet_range" | "data_table")[];
  destructive: boolean; supports_preview: boolean;
  /** v0.8.0: extra targets the operation needs (join: 1), always a new table, and where a sheet-range run writes. */
  extra_inputs?: number; creates_table?: boolean; sheet_output?: "in_place" | "new_table";
}

/** v0.5.0 (ADR-016): cells of another sheet changed by cross-sheet recalculation. */
export interface SheetPatch { sheet_id: string; before: Cell[]; after: Cell[] }
export interface SheetCells { sheet_id: string; cells: Cell[] }

/** v0.15.0: a data-validation rule (the drop-down list). Only `list` rules are made in the app; others are kept as they are. */
export interface Validation {
  ranges: Range[]; kind: "list" | "whole" | "decimal" | "date" | "time" | "textLength" | "custom";
  items?: string[] | null; source?: string | null; operator?: string | null; formula1?: string | null; formula2?: string | null;
  allow_blank?: boolean; show_dropdown?: boolean; show_error?: boolean; error_title?: string | null; error?: string | null;
  prompt_title?: string | null; prompt?: string | null; error_style?: "stop" | "warning" | "information"; editable?: boolean;
}
/** v0.16.0: a conditional-format rule. The app makes cellIs / containsText / duplicateValues / uniqueValues rules; others are kept as they are. */
export interface ConditionalFormat {
  ranges: Range[]; kind: "cellIs" | "containsText" | "duplicateValues" | "uniqueValues" | "other";
  operator?: string | null; formula1?: string | null; formula2?: string | null; text?: string | null;
  fill_color?: string | null; font_color?: string | null; bold?: boolean; stop_if_true?: boolean;
  dxf_id?: number | null; raw?: string | null; editable?: boolean;
}
/** v0.18.0: give rows (0-based) a custom height in points, or the default again when height is null. */
export interface SetRowHeightsRequest { base_seq: number; sheet_id?: string; rows: number[]; height: number | null }
/** v0.19.0: read-only share links. The token is shown once; the page is /s/<token>. */
export interface ShareLink { id: string; created_at: string; expires_at?: string | null }
export interface ShareCreated extends ShareLink { token: string; path: string }
export interface CreateShareRequest { expires_in_days?: number | null }
export interface SharedWorkbook { name: string; sheets: SheetMeta[] }
export interface ConditionalFormatList { sheet_id: string; rules: ConditionalFormat[] }
export interface SetConditionalFormatRequest { base_seq: number; range: Range; rule?: ConditionalFormat | null }
export interface CellLook { r: number; c: number; fill_color?: string | null; font_color?: string | null; bold?: boolean }
export interface ConditionalLook { sheet_id: string; row0: number; col0: number; rows: number; cols: number; cells: CellLook[] }
export interface ValidationList { sheet_id: string; validations: Validation[] }
export interface SetValidationRequest { base_seq: number; range: Range; validation?: Validation | null }

/** v0.29.0: shapes and pictures, text boxes or sparklines changed; applied by the API, never by an engine. */
export interface PageItemsDelta {
  kind: "page_items"; sheet_id: string; what: "shapes" | "text_boxes" | "sparklines";
  removed: [number, Record<string, unknown>][]; added: [number, Record<string, unknown>][];
  changed: { id: string; before: Record<string, unknown>; after: Record<string, unknown> }[];
}
export type Delta =
  | { kind: "cell_patch"; sheet_id: string; before: Cell[]; after: Cell[]; others?: SheetPatch[]; styles?: StyleInfo[]; merges_removed?: [number, number, number, number][]; merges_added?: [number, number, number, number][]; arrays_removed?: [number, number, number, number][]; sidecars?: { name: string; before: unknown; after: unknown }[] }
  | { kind: "table_version"; table_id: string; from_version: number; to_version: number }
  | { kind: "range_snapshot"; sheet_id: string; range: Range; before_ref: string; after_ref: string; cell_count: number }
  | { kind: "sheet_structure"; sheet_id: string; change: Record<string, unknown> }
  | { kind: "sheet_meta"; sheet_id: string; what: "validations" | "conditional_formats" | "row_heights"; before: Validation[]; after: Validation[]; cf_before?: ConditionalFormat[]; cf_after?: ConditionalFormat[]; rh_before?: Record<number, number>; rh_after?: Record<number, number> }
  | PageItemsDelta;

export interface OperationResult {
  status: "ok" | "error"; affected: { cells?: number; rows?: number };
  delta?: Delta; warnings: Warning[]; errors: ValidationError[]; output?: Target;
}
export interface PreviewResult { columns: string[]; rows: unknown[][]; total_rows?: number; warnings: Warning[] }

export interface PipelineStep { type: string; schema_version: number; params: Record<string, unknown>; label?: string; extra_targets?: Target[]; extra_target_inputs?: string[] }
export interface Pipeline { id?: string; name: string; input_kind: "sheet_range" | "data_table"; steps: PipelineStep[] }
export interface ToolInput { name: string; kind: "column" | "range" | "value" | "table"; label: string; required: boolean; default?: unknown }
export interface Tool { id?: string; owner_id?: string; name: string; description: string; pipeline: Pipeline; inputs: ToolInput[]; created_at?: string; version?: number; updated_at?: string }

export interface HistoryEntry {
  id: string; document_id: string; seq: number; operation: Operation; delta: Delta;
  label: string; created_at: string; undone: boolean;
}

export type ChartColumn = string | number;
export type ChartAggregate = "sum" | "avg" | "count" | "min" | "max" | "count_distinct" | "median";
export type ChartType = "bar" | "line" | "pie" | "scatter" | "area" | "histogram" | "boxplot" | "heatmap" | "treemap" | "waterfall";
export interface ChartSeries { name?: string; value_col: ChartColumn; category_col?: ChartColumn; aggregate?: ChartAggregate }
/** v0.7.0: one row test; all filters of a chart are AND-ed (same operators as the `filter` operation). */
export interface ChartFilter {
  column: ChartColumn;
  op: "eq" | "ne" | "gt" | "ge" | "lt" | "le" | "between" | "contains" | "not_contains" | "starts_with" | "ends_with" | "is_empty" | "is_not_empty";
  value?: boolean | number | string | null; value2?: boolean | number | string | null;
}
/** v0.7.0: category order; `value` sorts by the sum of the series values; `order` puts those categories first. */
export interface ChartSort { by: "source" | "category" | "value"; direction: "asc" | "desc"; order?: (string | number)[] | null }
/** v0.7.0: keep the top/bottom N categories; `other` merges the rest into one category. */
export interface ChartLimit { top_n: number; end: "top" | "bottom"; other: boolean }
/** v0.7.0: how a date category is read and grouped (`granularity` null keeps every date). */
export interface ChartTime { granularity?: "day" | "month" | "quarter" | "year" | null; calendar: "gregorian" | "jalali" | "hijri" }
export interface ChartOptions {
  stacked: boolean; legend: boolean; axis_titles?: Record<string, string> | null;
  stack?: "none" | "stacked" | "percent" | null; orientation?: "vertical" | "horizontal";
  labels?: "none" | "value" | "percent"; nulls?: "gap" | "zero"; donut?: boolean;
  bins?: number | null; bin_width?: number | null; as_percent?: boolean; outliers?: boolean; // v0.7.0 histogram / boxplot
  show_total?: boolean; totals?: string[]; // v0.7.0 waterfall
  column_types?: Record<string, "nominal" | "ordinal" | "discrete" | "continuous" | "temporal" | "identifier" | "boolean"> | null; // the person's own column types, by column index
}
export interface ChartSpec {
  schema_version: number; id?: string; document_id: string;
  type: ChartType; title?: string; source: Target;
  series: ChartSeries[];
  options: ChartOptions;
  series_by?: ChartColumn | null; // one series per value (heatmap: the columns; treemap: the second level)
  series_sort?: ChartSort | null; series_limit?: ChartLimit | null; // order / Top N of those series (v0.7.0)
  filters?: ChartFilter[]; sort?: ChartSort | null; limit?: ChartLimit | null; time?: ChartTime | null;
  /** v0.22.0: where the chart is drawn on a sheet (px); absent = only in the chart list. */
  placement?: ChartPlacement | null;
  /** v0.23.0: part name of the xlsx chart this one was made from; that chart is then not drawn again beside it. */
  origin?: string | null;
}
/** v0.22.0 */
export interface ChartPlacement { sheet_id: string; r: number; c: number; dx: number; dy: number; w: number; h: number }
/** v0.7.0: something to tell the person about what the chart shows. Codes: rows_excluded, empty_values,
 *  negative_values, categories_limited, other_merged, sampled, dates_unreadable, extra_series_ignored,
 *  small_sample, outliers_limited, zero_values, totals_unmatched. */
export interface ChartNote { code: string; params: Record<string, unknown> }
export interface ChartData {
  categories: (string | number)[]; series: { name: string; values: (number | null)[] }[];
  categories_kind?: "category" | "time" | "number" | null; labels?: string[] | null;
  notes?: ChartNote[]; meta?: Record<string, unknown> | null;
}

/** v0.7.0: cheap facts about one source column; `looks_like` and `default_aggregate` are hints, never verdicts. */
export interface ChartColumnProfile {
  index: number; name: string; kind: "number" | "text" | "date" | "bool" | "empty";
  nulls: number; distinct: number; min?: number | string | null; max?: number | string | null; mean?: number | null;
  date_text?: "gregorian" | "jalali" | null; looks_like?: "category" | "measure" | "time" | "identifier" | null;
  stat_type?: "nominal" | "ordinal" | "discrete" | "continuous" | "temporal" | "identifier" | "boolean" | null;
  default_aggregate?: ChartAggregate | null;
}
/** A chart that fits the columns, mapping filled in (column indexes). `reason` is a stable key to translate. */
export interface ChartSuggestion { type: ChartSpec["type"]; series: ChartSeries[]; time?: ChartTime | null; limit?: ChartLimit | null; series_by?: ChartColumn | null; reason: string }
export interface ChartProfile { rows: number; columns: ChartColumnProfile[]; suggestions: ChartSuggestion[] }
export interface ChartProfileRequest { source: Target }

/** v0.9.0: rule based suggestions of operations. `rule` is a stable key to translate (suggest.<rule>.title / .reason);
 *  `evidence` holds numbers only ({n}, {share}, {d}), never cell values. */
export interface SuggestionRequest { source: Target; columns?: string[] | null; limit?: number }
export interface Suggestion {
  rule: string; operation: string; params: Record<string, unknown>; columns: string[]; score: number;
  evidence: Record<string, number | string>;
}
export interface SuggestionResult { rows: number; sampled: boolean; suggestions: Suggestion[] }

/** v0.14.0: formula audit. `kind` is a key to translate (audit.<kind>). */
export interface AuditIssue { kind: string; sheet_id: string; r: number; c: number; detail: Record<string, string | number> }
export interface AuditResult { sheet_id: string; scanned: number; issues: AuditIssue[]; total: number; truncated: boolean }

/** v0.13.0: named moments of a document's history, and the changes of one cell. */
export interface VersionMark { id: string; name: string; seq: number; created_at: string; reachable: boolean }
export interface VersionMarkRequest { name: string }
export interface VersionRestoreRequest { base_seq: number }
export interface CellChange { seq: number; label: string; created_at: string; undone: boolean; before?: Cell | null; after?: Cell | null }
export interface CellHistory { sheet_id: string; r: number; c: number; changes: CellChange[]; truncated: boolean }

/** v0.11.0: merged ranges of a sheet; `total` can exceed the listed ranges. Unmerge copies the top-left value into the rest. */
export interface MergeList { total: number; ranges: Range[] }
/** `CellPatchDelta.merges_removed` (v0.11.0) lists [r0, c0, r1, c1] of each merge a change removed. */
/** v0.17.0: merge a range; refused with `merge.would_clear` unless `confirm_clear` when other cells hold values. */
export interface MergeRequest { base_seq: number; range: Range; confirm_clear?: boolean }
export interface UnmergeRequest { base_seq: number; fill?: boolean; ranges?: Range[] | null }

/** v0.10.0: what a cell holds and, for an error, why (rule based, read only). `kind` of a cause is a key to translate. */
export interface ExplainRef {
  sheet_id?: string | null; r0: number; c0: number; r1: number; c1: number; value?: CellValue | null;
  cells: number; blanks: number; numbers: number; texts: number; errors: number;
}
export interface ExplainCause { kind: string; sheet_id?: string | null; r?: number | null; c?: number | null; detail: Record<string, string | number> }
export interface CellExplanation {
  sheet_id: string; r: number; c: number; formula?: string | null; value?: CellValue | null; error?: string | null;
  functions: string[]; references: ExplainRef[]; causes: ExplainCause[];
}

export interface ErrorDetail { code: string; path?: string; message: string; hint?: string }
export interface ApiError { code: string; message: string; details: ErrorDetail[]; request_id: string }
export interface ApiErrorEnvelope { error: ApiError }
export interface ApiSuccess<T> { data: T; meta?: { request_id: string; next_cursor?: string } }
export interface Job {
  id: string; kind: "import" | "export" | "operation";
  status: "queued" | "running" | "succeeded" | "failed";
  progress?: number; result_ref?: string; error?: ApiError;
}

export const ERROR_CODES = [
  "bad_request", "validation_failed", "unauthenticated", "forbidden", "not_found",
  "version_conflict", "operation_conflict", "file_too_large", "unsupported_media_type",
  "unsupported_workbook", "import_failed", "rate_limited", "internal_error",
] as const;

/** v0.20.0: one side of a cell border. */
export type BorderLineStyle = "thin" | "medium" | "thick" | "dashed" | "dotted" | "double" | "hair";
export interface BorderEdge { style: BorderLineStyle; color?: string | null }
export interface BorderChange { preset: "all" | "outer" | "top" | "bottom" | "left" | "right" | "inside" | "none"; style?: BorderLineStyle; color?: string | null }
export interface StyleInfo {
  id: number; number_format?: string; bold: boolean; italic: boolean; underline: boolean; strike: boolean;
  font_name?: string; font_size?: number; font_color?: string; fill_color?: string;
  halign?: "left" | "center" | "right" | "justify"; wrap: boolean; base_id?: number;
  border_left?: BorderEdge | null; border_right?: BorderEdge | null; border_top?: BorderEdge | null; border_bottom?: BorderEdge | null;
}
export interface FormatChange {
  number_format?: string | null; bold?: boolean | null; italic?: boolean | null; underline?: boolean | null; strike?: boolean | null;
  font_name?: string | null; font_size?: number | null; font_color?: string | null; fill_color?: string | null;
  halign?: "left" | "center" | "right" | "justify" | null; wrap?: boolean | null;
  borders?: BorderChange | null;
}
export interface FormatPart { range: Range; change: FormatChange }
export interface FormatRequest { base_seq: number; range: Range; change: FormatChange; extra?: FormatPart[] }
export interface PasteFormatRequest { base_seq: number; source: Range; target: Range }
export interface SheetLayout {
  sheet_id: string; col_widths: Record<number, number>; row_heights: Record<number, number>;
  hidden_cols: number[]; hidden_rows: number[]; merges: Range[];
}
export interface User { id: string; username: string; role: "user" | "admin" }
export interface AuthResult { user: User; csrf_token: string }
export interface CellEditRequest { base_seq: number; edits: CellEdit[] }
export interface FindResult { matches: { r: number; c: number }[]; truncated: boolean }
export interface FillRequest { base_seq: number; source: Range; target: Range }
export interface StructureRequest { base_seq: number; axis: "row" | "col"; op: "insert" | "delete"; at: number; count: number }
export interface SheetOpRequest { base_seq: number; op: "rename" | "visible" | "move" | "add" | "delete" | "copy"; sheet_id?: string; name?: string; visible?: "visible" | "hidden"; to?: number }
export interface OperationRequest { base_seq: number; operation: Operation; confirm_destructive: boolean }
export interface CellsChangedResult { history_entry: HistoryEntry; sheet_id: string; cells: Cell[]; others?: SheetCells[] }

export type ColumnKind = "empty" | "num" | "str" | "bool" | "date" | "mixed";
export interface ColumnarColumn { kind: ColumnKind; values: unknown[] }
export interface ColumnarRange { range: Range; columns: ColumnarColumn[]; has_formulas: boolean }

/** v0.22.0: charts and pivot tables inside an opened xlsx file (shown, never changed in the file). */
export interface ObjectAnchor { r0: number; c0: number; dx0: number; dy0: number; r1?: number | null; c1?: number | null; dx1: number; dy1: number; w?: number | null; h?: number | null }
export interface ExcelChartSeries { name?: string | null; categories: (string | number | null)[]; values: (number | null)[]; x_values?: (number | null)[] | null; refs: string[] }
export interface ExcelChartSource { range: Range; category_col?: number | null; value_cols: number[] }
export interface ExcelChart {
  id: string; sheet_id: string; name?: string | null; title?: string | null;
  type: "bar" | "line" | "pie" | "scatter" | "area" | "other";
  horizontal: boolean; stack: "none" | "stacked" | "percent"; donut: boolean; legend: boolean;
  axis_titles: Record<string, string>; anchor: ObjectAnchor; series: ExcelChartSeries[];
  source?: ExcelChartSource | null; warnings: string[];
}
export interface ExcelPivotValue { field: string; func: string; name?: string | null }
export interface ExcelPivot {
  id: string; sheet_id: string; name: string; location: Range;
  source_sheet?: string | null; source_ref?: string | null; source_name?: string | null;
  rows: string[]; cols: string[]; filters: string[]; values: ExcelPivotValue[]; values_on: "cols" | "rows"; warnings: string[];
}
export interface SheetObjects { sheet_id: string; charts: ExcelChart[]; pivots: ExcelPivot[] }

/** v0.24.0: comments and links the opened xlsx file carries (shown, not edited). */
export interface FileComment { sheet_id: string; r: number; c: number; author: string; text: string; threaded: boolean }
export interface FileExtras { comments: FileComment[]; external_links: string[] }
