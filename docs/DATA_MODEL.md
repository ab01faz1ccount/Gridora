# Gridora — Data Model & Shared Representations

Types are written as TypeScript-style pseudo-schemas; the normative form is `contracts/` (pydantic for Python, a mirrored `index.ts`).

Conventions: IDs are UUIDv4 strings. Rows/columns on the wire are **0-based integers**. A1 notation appears only inside formula text and UI labels. Timestamps are ISO-8601 UTC. All schemas carry `schema_version`.

## 1. Workspace and files

```ts
Workspace  { id, owner_id, name, created_at }
FileRecord { id, workspace_id, owner_id, kind: "workbook"|"table"|"original",
             display_name, size_bytes, sha256, created_at,
             parent_id?: string }          // version chain; originals are immutable
```
Storage path is derived server-side from `owner_id` + `id`; never returned to clients.

## 2. Workbook

```ts
Workbook {
  id, file_id, name,
  sheets: SheetMeta[],            // ordered
  defined_names: DefinedName[],
  date_system: "1900"|"1904",
  compat: CompatibilityReport     // latest import/export report
}
SheetMeta { id, name, index, visible: "visible"|"hidden"|"very_hidden",
            row_count, col_count, frozen?: {rows:number, cols:number}, rtl: boolean }
DefinedName { name, scope: "workbook"|string /*sheet_id*/, ref: string }
```

## 3. Worksheet cells

Cells are sparse. The wire format for a window is columnar-friendly:

```ts
CellWindow { sheet_id, row0, col0, rows, cols,
             cells: Cell[] }           // only non-empty cells
Cell {
  r: number, c: number,
  v?: CellValue,                      // computed/stored value
  f?: string,                         // formula text, "=SUM(A1:A10)"
  s?: number,                         // style id
  t?: string                          // number-format id/hint
}
CellValue = { k:"num", n:number } | { k:"str", s:string } | { k:"bool", b:boolean }
          | { k:"err", e:"#DIV/0!"|"#N/A"|"#NAME?"|"#NULL!"|"#NUM!"|"#REF!"|"#VALUE!" }
          | { k:"date", iso:string }   // display convenience; stored as serial number internally
```
`Range = { sheet_id, r0, c0, r1, c1 }` (inclusive).

## 4. Structured Data Table

```ts
DataTable {
  id, workspace_id, name, version: number,
  columns: Column[], row_count,
  source?: TableSource                 // link back to sheet range, if any
}
Column { name, dtype: "int64"|"float64"|"bool"|"string"|"date"|"datetime"|"decimal",
         nullable: boolean, display_format?: string }
TableSource { kind:"sheet_range", workbook_id, range: Range, link: "snapshot"|"refreshable" }
```
- Contents are Parquet, immutable per version. Editing a table creates a new version.
- **Bridge:** `sheet → table` (header row detection, dtype inference with a preview and user override) and `table → sheet` (write values to a range/new sheet). Refreshable links re-run the import on demand; they never auto-overwrite user edits without confirmation.

## 5. Operations and pipelines

```ts
Target = { kind:"sheet_range", sheet_id, range: Range } | { kind:"data_table", table_id }

Operation {
  id, type: string,                    // key in the operation registry, e.g. "sort", "dedupe"
  schema_version, target: Target,
  extra_targets: Target[],             // e.g. right table of a join; API verifies ownership of ALL targets
  params: object                       // validated against the op's param schema
}

OperationDescriptor {                  // what the registry exposes; drives GUI forms
  type, label, category, description,
  params_schema: JSONSchema, targets: ("sheet_range"|"data_table")[],
  destructive: boolean, supports_preview: boolean
}

OperationResult {
  status: "ok"|"error",
  affected: { cells?: number, rows?: number },
  delta: Delta,                        // how to undo/redo (see §6)
  warnings: Warning[],
  output?: Target                      // e.g. a pivot creating a new table
}

Pipeline { id, name, steps: PipelineStep[], input_kind: "sheet_range"|"data_table" }
PipelineStep { type: string, schema_version: number, params: object, label?: string,
               extra_targets?: Target[],          // v0.8.0: e.g. the right-hand table of a join
               extra_target_inputs?: string[] }   // v0.8.0: names of tool inputs of kind "table", bound to extra_targets at run time
// flat; contracts/ is normative
// Tool bindings: a param value {"$input": "<name>"} is replaced at run time (bind_tool).
```
Execution contract (implemented by `dataops`):
`describe() → OperationDescriptor`, `validate(op) → ValidationError[]`, `preview(op, limit) → PreviewResult` (no mutation), `apply(op) → OperationResult`.

## 6. History, undo/redo

```ts
HistoryEntry { id, document_id, seq, operation: Operation, delta: Delta,
               label, created_at, undone: boolean }
Delta = { kind:"cell_patch", sheet_id, before: Cell[], after: Cell[] }       // sheet edits; includes recalculated dependents
      | { kind:"table_version", table_id, from_version, to_version }          // table edits; from_version 0 = "table was created"
      | { kind:"sheet_structure", ... }                                        // insert/delete/rename; defined by engine
      | { kind:"page_items", sheet_id, what, removed, added, changed }        // shapes, text boxes, sparklines: only the items that differ
```
Undo applies the inverse; redo re-applies. A new operation after an undo truncates the redo tail. Entries the saved file already holds are marked (`in_file`): undoing one is replayed as its inverse when the workbook is rebuilt, and if a newer edit truncates it, it is kept hidden (`discarded`) until the next save. History is per document, capped at 5,000 entries. At the cap the oldest entries that are already part of the saved file are dropped; only when all 5,000 are unsaved is a new edit refused (`history.full`), and saving makes room. Compaction into snapshots is not implemented.

## 7. Reusable tools and workflows

```ts
Tool { id, owner_id, name, description, pipeline: Pipeline,
       inputs: ToolInput[], created_at }
ToolInput { name, kind:"column"|"range"|"value"|"table", label, required }   // parameters bound at run time; "table" = a Target (a second table)
```
A Tool is a saved, parameterized Pipeline. Running a Tool binds its inputs to a Target and produces ordinary history entries: one per step, on a workbook (`sheet_range` tools) or on a Data Table (`data_table` tools, one table version per step). A step that always creates a new table (`OperationDescriptor.creates_table`) cannot be part of a saved-tool run yet. No scripting language in v1.

## 8. Chart specification

```ts
ChartSpec {
  id, document_id, type: "bar"|"line"|"pie"|"scatter"|"area"|"histogram"|"boxplot"|"heatmap"|"treemap"|"waterfall",
  title?, source: Target,
  series: { name?, value_col, category_col?,
            aggregate?: "sum"|"avg"|"count"|"min"|"max"|"count_distinct"|"median" }[],
  options: { stacked?, legend?, axis_titles?: {x?,y?},                       // legacy
             stack?: "none"|"stacked"|"percent", orientation?: "vertical"|"horizontal",
             labels?: "none"|"value"|"percent", nulls?: "gap"|"zero", donut?,   // v0.7.0
             bins?: 2..200, bin_width?: >0, as_percent?, outliers?,             // histogram / boxplot
             show_total?, totals?: string[] },                                  // waterfall
  // v0.7.0, all optional:
  series_by?: column,                      // one series per value of this column (one `series` entry);
                                           // heatmap: its columns (required); treemap: second level (optional)
  series_sort?: ..., series_limit?: ...,   // order / Top N of that second dimension (heatmap columns; treemap parts per box)
  filters?: { column, op, value?, value2? }[],   // AND-ed; same operators as the `filter` operation
  sort?: { by: "source"|"category"|"value", direction, order?: [..] },
  limit?: { top_n, end: "top"|"bottom", other?: boolean },
  time?: { granularity?: "day"|"month"|"quarter"|"year", calendar: "gregorian"|"jalali"|"hijri" }
}
ChartData { categories, series: {name, values: (number|null)[]}[],
            categories_kind?: "category"|"time"|"number", labels?: string[],   // v0.7.0
            notes?: { code, params }[], meta? }
```
A spec stores references and settings, never data. A spec saved before 0.7.0 loads unchanged: every new field is optional and absence means the old behaviour. `dataops` turns a ChartSpec + source into plain categories and series; the web app draws them (hand-written SVG, no chart library). The spec is renderer-independent.

`ChartProfile { rows, columns: ChartColumnProfile[], suggestions: ChartSuggestion[] }` answers "what is in this source and what chart fits" for the Chart Builder (`POST /documents/{id}/charts/profile`); `POST .../charts/preview` returns `ChartData` for an unsaved spec. Suggestions are optional and editable, never the only way to a chart.

Rules the engine follows (tested in `packages/dataops/tests/test_charts_engine.py`):
- **Empty is not zero.** A group whose values are all empty is empty (a gap), not 0; `nulls: "zero"` is an explicit user choice. Counts are real zeros.
- **Nothing disappears silently.** Rows or values a chart cannot draw (empty/unreadable dates, scatter points missing x or y, negative pie values, sampled points, Top N) are reported in `ChartData.notes`. Note codes: `rows_excluded {count, reason}`, `dates_unreadable {count, examples}`, `empty_values {count}`, `negative_values {count}`, `categories_limited {shown, total}`, `other_merged {count}`, `sampled {kept, total}`, `extra_series_ignored {count}`, `small_sample {count, minimum}`, `outliers_limited {shown, total}`.
- **Time is time.** A date column (or a text column with `time` set) becomes a chronological axis in the chosen calendar; Jalali and Hijri text dates (`1404/01/05`, `1446/09/30`) in any digit script are read as dates when `time.calendar` says which. Hijri is the tabular civil calendar, the same rule the grid uses (`persian/hijri.py`, checked against the engine over 500 years); it can differ by a day from the observed calendar, and dates before 1 Muharram 1 AH are reported as unreadable. In the Chart Builder a real date column starts in the person's display calendar. `labels` carry the display text (`1404/01`), `categories` the bucket start date (ISO).
- **Filters never touch the source**, they only change what the chart reads.
- **Top N** ranks categories by the sum of their series values; "Other" is only allowed for sums and counts and always comes last; it is refused on a time axis.
- **Histogram** reads one numeric column: automatic bins use the Freedman–Diaconis width (Sturges when the spread is zero) rounded to 1/2/5 x 10^k and kept between 5 and 50 bins; `bins` gives exactly that many equal bins, `bin_width` bins that start on a multiple of the width (at most 200). A value on an edge belongs to the bin on its right; the maximum closes the last bin. `meta = {kind:"histogram", edges, counts, total, percent}`.
- **Box plot** reads one numeric column, optionally by group (at most 50 groups, in source order or sorted by name/median). Quartiles use linear interpolation (Excel `QUARTILE.INC`); whiskers reach the furthest value within 1.5 x IQR of the box; points beyond are outliers (at most 300 per group are sent, the rest counted). Groups with fewer than 5 values are computed but flagged (`small_sample`). `meta = {kind:"boxplot", boxes:[{category, n, min, q1, median, q3, max, whisker_low, whisker_high, outliers, outlier_count}], whisker, quartiles}`.
- **Heatmap**: rows = `category_col`, columns = `series_by`, one value; rows are combined with the aggregate (sum when none is given). A pair with no rows is an empty cell (`null`), not zero, and is not a warning; a real zero is a value. Rows are ordered/limited with `sort`/`limit`, columns with `series_sort`/`series_limit` ("Other" only for sum/count); more than 200 rows or 30 columns is refused with a way out. `meta = {kind:"heatmap", rows, columns, cells, min, max, aggregate, empty_cells}`.
- **Treemap**: area = value, boxes by `category_col`, optionally `series_by` inside each box. Zero, negative and empty values cannot have an area: they are left out and counted (`zero_values`, `negative_values`, `empty_values`); nothing positive is an error. With a second level the parts add up to the box, so only sum/count are accepted. Biggest first unless `sort` says otherwise; Top N + "Other" on the boxes (`limit`) and on the parts of each box (`series_limit`); more than 500 boxes is refused with a way out. `meta = {kind:"treemap", total, aggregate, levels, nodes:[{name, value, children:[{name, value}]}]}`; the browser lays the boxes out (squarified).
- **Waterfall**: steps keep the order of the rows (dates are grouped by period and put in time order; `sort` by change is allowed unless totals are marked). Every step starts where the previous ended; running totals are rounded to 12 significant digits of the largest step so 0.1 + 0.2 − 0.3 is 0. Empty changes are left out and counted, never zero. A step named in `options.totals` becomes a total bar showing the running sum (its own value is ignored); `show_total` appends a final bar (`Σ`, which the browser names in the person's language). Aggregates: none (each row a step), sum or count. Top N, split series and averages are refused; at most 100 steps. `meta = {kind:"waterfall", steps:[{name, delta, start, end, type: increase|decrease|zero|total|final}], total, final}`.
- **Scatter** shows rows as they are (no aggregate); above 5,000 points it keeps every k-th row (deterministic) and says so.

## 9. Validation errors and compatibility warnings

```ts
ValidationError { code, path: string /*JSON pointer into params*/, message, hint? }
Warning { code, severity:"info"|"warn", message, location?: string }

CompatibilityReport {
  source: "import"|"export", generated_at,
  items: CompatItem[],
  summary: { supported:number, partial:number, unsupported:number }
}
CompatItem {
  code: string,                        // stable, e.g. "xlsx.pivot_table"
  status: "supported"|"partial"|"unsupported",
  preserved: boolean,                  // original bytes kept for round-trip
  editable: boolean,                   // user can modify in Gridora
  location?: string, message: string
}
```
