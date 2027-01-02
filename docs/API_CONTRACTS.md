# Gridora — API Contracts

Base path `/api/v1`. JSON only (except uploads and downloads). Types refer to DATA_MODEL.md; `contracts/` is normative.

## 1. Envelope

Success: `{ "data": <T>, "meta"?: { "request_id": string, "next_cursor"?: string } }`

Error: 
```json
{ "error": { "code": "validation_failed", "message": "Human-readable",
             "details": [ { "code": "...", "path": "/params/column", "message": "...", "hint": "..." } ],
             "request_id": "…" } }
```

| HTTP | `error.code` examples |
|---|---|
| 400 | `bad_request`, `validation_failed` |
| 401 | `unauthenticated` |
| 403 | `forbidden` |
| 404 | `not_found` (also returned for other users' resources) |
| 409 | `version_conflict`, `operation_conflict` |
| 413 | `file_too_large` |
| 415 | `unsupported_media_type` |
| 422 | `unsupported_workbook`, `import_failed` |
| 429 | `rate_limited` |
| 500 | `internal_error` |

Code strings are stable and part of the contract.

## 2. Auth

| Method | Path | Notes |
|---|---|---|
| POST | `/auth/login` | sets session cookie, returns user |
| POST | `/auth/logout` | |
| GET | `/auth/me` | |
| GET | `/auth/config` | public: `{registration_enabled, password_min_length}` for the sign-in page |
| POST | `/auth/register` | body `{username, password}` → 201 `AuthResult` and a session cookie; always a plain `user`; refused with `validation_failed` (`auth.username_invalid`, `auth.password_too_short`, `auth.password_common`), `operation_conflict` (`auth.username_taken`, `auth.registration_full`), `forbidden` (`auth.registration_disabled`), `rate_limited` (per IP) |
| POST | `/auth/password` | body `{current_password, new_password}` → 204; needs the session and CSRF token; ends every other session of the user |
All mutating requests require the CSRF header `X-CSRF-Token`.

## 3. Workspaces and files

| Method | Path | Notes |
|---|---|---|
| GET/POST | `/workspaces` | list / create |
| GET/PATCH/DELETE | `/workspaces/{id}` | delete is destructive; requires `?confirm=true` |
| GET | `/workspaces/{id}/files` | |
| POST | `/workspaces/{id}/files` | multipart upload → returns `{ file, job_id }` |
| POST | `/workspaces/{id}/files/new` | `{ name, rtl? }` → an empty workbook, imported like an upload → `{ file, job_id }` |
| GET | `/files/{id}/download` | streams a stored version |
| PATCH | `/files/{id}` | `{name}` → renames the card: the file and all its versions (the format ending is kept) |
| DELETE | `/files/{id}?confirm=true` | 204; deletes the file, all its versions, the open workbook, charts and tools; 409 without `confirm` |

## 4. Jobs

| Method | Path | Notes |
|---|---|---|
| GET | `/jobs/{id}` | job status (below) |
| GET | `/jobs/{id}/compatibility` | v0.6.1: the export `CompatibilityReport` of a finished export job; 404 for other jobs |

`GET /jobs/{id}` → `{ id, kind:"import"|"export"|"operation", status:"queued"|"running"|"succeeded"|"failed", progress?:number, result_ref?:string, error?:ApiError }`

## 5. Workbooks

| Method | Path | Notes |
|---|---|---|
| POST | `/files/{id}/open` | creates/loads a working copy, returns `Workbook` + `CompatibilityReport` |
| GET | `/workbooks/{id}` | metadata |
| GET | `/workbooks/{id}/sheets/{sheet_id}/cells?r0&c0&rows&cols` | returns `CellWindow` (max window size enforced) |
| PATCH | `/workbooks/{id}/sheets/{sheet_id}/cells` | body `{ edits: [{r,c,value?|formula?}] }` → one history entry |
| GET | `/workbooks/{id}/sheets/{sheet_id}/date-columns` | v0.6.0: `DateColumns` (columns that hold dates; detection only) |
| GET | `/workbooks/{id}/sheets/{sheet_id}/find` | `q`, `match_case`, `whole_cell`, `in_formulas`, `after_row`/`after_col`, `limit` → `FindResult {matches:[{r,c}], truncated}`; row-major; Persian/Arabic digits and yeh/kaf match their Latin/Persian forms |
| GET | `/workbooks/{id}/sheets/{sheet_id}/cells/{r}/{c}/explain` | v0.10.0: returns `CellExplanation`: the cell's formula, functions, what the references hold and, for an error, the likely causes (rule based, read only); needs the real engine |
| GET | `/workbooks/{id}/sheets/{sheet_id}/validations` | v0.15.0: returns `ValidationList`: the sheet's data-validation rules (drop-down lists made here are `editable`; the file's other kinds are kept as they are) |
| PUT | `/workbooks/{id}/sheets/{sheet_id}/validations` | v0.15.0: body `SetValidationRequest` (`base_seq`, `range`, `validation` or null to remove): makes the range a drop-down list (cutting it out of any rule that covered it), as ONE undoable history entry (`SheetMetaDelta`); 400 `validation.bad_items` / `validation.list_too_long` / `validation.bad_source` / `validation.only_lists`, 409 `validation.overlaps_locked` / `validation.no_change` |
| GET | `/workbooks/{id}/sheets/{sheet_id}/price-links` | returns `{links}`: the cells of the sheet that get their price from a web address (`r`, `c`, `url`, `unit`, `price` in rial, `checked_at`) |
| PUT | `/workbooks/{id}/sheets/{sheet_id}/price-links` | body `{base_seq, r, c, url, unit?}`: reads the price at `url` (JSON-LD, meta, microdata, price elements; toman is converted to rial), writes it into the cell as ONE undoable edit and keeps the link; answers `{link, result}`; 400 `price.not_found` / `price.unit_unknown` (message = the number the page shows; send `unit` to answer) / `price.bad_url` / `price.blocked_host` / `price.page_error` / `price.unreachable` |
| POST | `/workbooks/{id}/sheets/{sheet_id}/price-links/refresh` | body `{base_seq}`: updates every link of the sheet (max 60) in one history entry; answers `{items: [{r, c, ok, price, error}], result}` |
| DELETE | `/workbooks/{id}/sheets/{sheet_id}/price-links?r=&c=` | forgets the link; the cell keeps its price |
| GET | `/workbooks/{id}/sheets/{sheet_id}/text-boxes` | returns `{boxes}`: free text laid over the sheet, anchored to a cell (`id`, `r`, `c`, `dx`, `dy`, `w`, `h`, `text`, `size`, `bold`, `color`) |
| PUT | `/workbooks/{id}/sheets/{sheet_id}/text-boxes` | body `{boxes}` (max 100): replaces the sheet's text boxes; one history entry (undoable); optional `base_rev` / `base_seq`, 409 `version_conflict` when stale |
| GET | `/workbooks/{id}/sheets/{sheet_id}/sparklines` | returns `{sparklines}`: tiny charts drawn in a cell (`id`, `r`, `c`, source line `r0,c0,r1,c1`, `kind` line/column/winloss, `color`) |
| PUT | `/workbooks/{id}/sheets/{sheet_id}/sparklines` | body `{sparklines}` (max 200, source = one row or one column, max 500 values): replaces the sheet's sparklines; one history entry (undoable); optional `base_rev` / `base_seq`, 409 `version_conflict` when stale; they follow row/column inserts and deletes |
| GET | `/workbooks/{id}/sheets/{sheet_id}/pivots` | returns `{pivots}`: saved pivot reports (source `r0,c0,r1,c1` with header row, result anchor `out_r,out_c` and last extent `out_r1,out_c1`, `rows`/`cols` fields with optional Jalali `group`, `values` with `fn` sum/avg/count/min/max, `filters`, totals, `auto`) |
| PUT | `/workbooks/{id}/sheets/{sheet_id}/pivots` | body `{pivots}` (max 50): replaces the definitions; they follow row/column inserts and deletes |
| POST | `/workbooks/{id}/sheets/{sheet_id}/pivots/fields` | body source range: names, kind and distinct values of its columns for the field list |
| POST | `/workbooks/{id}/sheets/{sheet_id}/pivots/{pivot_id}/refresh` | body `{base_seq, grand, blank}`: computes the table from the source and writes only the cells that changed as one history entry; `changed:false` when nothing differs |
| GET | `/workbooks/{id}/sheets/{sheet_id}/shapes` | returns `{shapes}`: rectangles, ellipses, lines, arrows and pictures laid over the sheet, anchored to a cell (`id`, `kind`, `r`, `c`, `dx`, `dy`, `w`, `h`, `fill`, `stroke`, `width`, `data`) |
| PUT | `/workbooks/{id}/sheets/{sheet_id}/shapes` | body `{shapes}` (max 100): replaces the sheet's shapes; a picture carries a PNG/JPEG/GIF/WebP data URL (max ~330 KB each, 3 MB together); one history entry (undoable); optional `base_rev` / `base_seq`, 409 `version_conflict` when stale |
| POST | `/workbooks/{id}/goal-seek` | body `{sheet_id, target:{r,c}, goal, changing:{r,c}}`: finds the number for the changing cell that makes the formula cell reach `goal`; returns `{found, value, result, iterations}`; the sheet is left unchanged and nothing enters the history |
| POST | `/workbooks/{id}/shares` | v0.19.0: body `CreateShareRequest` (`expires_in_days` 1-365 or null): makes a read-only link; returns `ShareCreated` with the secret `token` and `path` (`/s/<token>`) ONCE (only its SHA-256 is stored); at most 20 live links per workbook |
| GET | `/workbooks/{id}/shares` | v0.19.0: the live links of the workbook (`ShareLink`: id, created_at, expires_at; never the secret) |
| DELETE | `/workbooks/{id}/shares/{share_id}` | v0.19.0: revokes a link at once (404 when it is not a live link of this workbook) |
| GET | `/shared/{token}` | v0.19.0: NO SIGN-IN, read only: returns `SharedWorkbook` (name and sheets, nothing about the owner or the file). A link that is unknown, revoked or expired is a plain 404. Answers carry `Cache-Control: no-store`, `Referrer-Policy: no-referrer`, `X-Robots-Tag: noindex`; 120 requests a minute per address (429) |
| GET | `/shared/{token}/sheets/{sheet_id}/cells?r0&c0&rows&cols` | v0.19.0: NO SIGN-IN, read only: a window of cells (same limits as the signed-in route) |
| GET | `/workbooks/{id}/sheets/{sheet_id}/row-heights` | v0.18.0: returns `SheetLayout` with only `row_heights` filled: 0-based row -> custom height in points (rows at the default height are absent) |
| PUT | `/workbooks/{id}/sheets/{sheet_id}/row-heights` | v0.18.0: body `SetRowHeightsRequest` (`base_seq`, `rows`, `height` 4-409 points, or null for the default again): ONE undoable history entry (`SheetMetaDelta`, `what = row_heights`); 400 for a height outside 4-409 or rows outside the sheet, 409 `rowheight.no_change` when nothing would change; `engine.not_implemented` on engines without `RowHeightEngine` |
| GET | `/workbooks/{id}/sheets/{sheet_id}/conditional-formats` | v0.16.0: returns `ConditionalFormatList`: the sheet's colour rules, first rule first (rules the app makes are `editable`; colour scales, formulas and the rest are kept as the file has them) |
| PUT | `/workbooks/{id}/sheets/{sheet_id}/conditional-formats` | v0.16.0: body `SetConditionalFormatRequest` (`base_seq`, `range`, `rule` or null to take the rules made here off the range): puts a rule on the range (it goes first and takes the range over from the rules made here), as ONE undoable history entry (`SheetMetaDelta`, `what = conditional_formats`); 400 `condformat.bad_color` / `bad_operator` / `needs_value` / `needs_look` / `only_simple` / `text_too_long` / `too_many`, 409 `condformat.no_change` |
| GET | `/workbooks/{id}/sheets/{sheet_id}/conditional-look?r0&c0&rows&cols` | v0.16.0: returns `ConditionalLook`: the fill colour, font colour and bold the rules give to the cells of the window (only cells that get a look are listed; blank cells never do) |
| GET | `/workbooks/{id}/sheets/{sheet_id}/audit` | v0.14.0: returns `AuditResult`: silent mistakes in the sheet's formulas (a typed number among formulas, a formula that differs from its neighbours, SUM-like functions over numbers stored as text); read only; needs the real engine |
| GET | `/documents/{id}/versions` | v0.13.0: returns `VersionMark[]` (named moments of the history; `reachable` says whether going back is still possible) |
| POST | `/documents/{id}/versions` | v0.13.0: body `VersionMarkRequest` (`name`), names the current moment; returns `VersionMark` |
| DELETE | `/documents/{id}/versions/{version_id}` | v0.13.0: forgets a name (history is untouched) |
| POST | `/documents/{id}/versions/{version_id}/restore` | v0.13.0: body `VersionRestoreRequest` (`base_seq`); goes back to that moment as a NEW undoable history entry, returns `CellsChangedResult`; 409 `version.same` / `version.newer` / `version.unreachable` / `version.not_restorable` (steps since then were not plain cell changes of one sheet) |
| GET | `/workbooks/{id}/sheets/{sheet_id}/cells/{r}/{c}/history` | v0.13.0: returns `CellHistory`: the history steps that changed the cell, newest first, with its before and after |
| GET | `/workbooks/{id}/file-extras` | v0.24.0: returns `FileExtras`: the comments (cell, author, text, `threaded`) and the external workbooks (`external_links`, never followed) the opened xlsx carries. Read-only; empty when there are none |
| GET | `/workbooks/{id}/sheets/{sheet_id}/objects` | v0.22.0: returns `SheetObjects`: the charts (`ExcelChart`: kind, title, place on the sheet, series with the values the cells hold now, and `source` when an editable chart of ours can be made from it) and pivot tables (`ExcelPivot`: place, source, fields) the opened xlsx has on the sheet. Read-only; empty for a workbook that has none or when the engine cannot read them |
| GET | `/workbooks/{id}/sheets/{sheet_id}/merges` | v0.11.0: returns `MergeList` (`total`, and the first `limit` ranges, default 2000); needs the real engine |
| POST | `/workbooks/{id}/sheets/{sheet_id}/merge` | v0.17.0: body `MergeRequest` (`base_seq`, `range`, `confirm_clear`): merges the range into one cell, keeping the top-left value, as ONE undoable history entry (`CellPatchDelta.merges_added`); 409 `merge.would_clear` while other cells hold values and `confirm_clear` is off (nothing changes), 409 `merge.overlaps` for a range that crosses a merge, 400 `merge.single_cell` / `merge.out_of_range` / `merge.too_large`; `engine.not_implemented` on engines without `MergeMakerEngine` |
| POST | `/workbooks/{id}/sheets/{sheet_id}/unmerge` | v0.11.0: body `UnmergeRequest` (`base_seq`, `fill`, optional `ranges`), returns `CellsChangedResult`: removes the merges and copies each top-left value into the cells it covered, as ONE undoable history entry (`CellPatchDelta.merges_removed`) |
| POST | `/workbooks/{id}/sheets/{sheet_id}/fill` | body `{ base_seq, source: Range, target: Range }` (target adjacent to source, same columns or rows) → `CellsChangedResult`; one history entry; series for numbers, formulas shift relative refs |
| GET | `/workbooks/{id}/styles` | `ids` (comma separated `Cell.s` values, at most 500) → `StyleInfo[]`: font, colours, alignment and number format of each cell format |
| POST | `/workbooks/{id}/sheets/{sheet_id}/format` | body `{ base_seq, range: Range, change: FormatChange, extra?: [{range, change}] }` (only the sent properties change, `null` restores the default; at most 50,000 cells per range; v0.26.0 `extra`: up to 500 more non-overlapping ranges in the same single history entry, e.g. a table's header, banded rows and total row; 400 if they overlap) → `CellsChangedResult`; one history entry |
| POST | `/workbooks/{id}/sheets/{sheet_id}/paste-format` | body `{base_seq, source, target}` (same sheet): gives `target` the look (font, colours, borders, number format) of `source` cell by cell in the same order, tiling when the target is a multiple of the source; values stay; one history entry |
| POST | `/workbooks/{id}/sheets/{sheet_id}/structure` | optional engine extension (`StructureEngine`): body `{ base_seq, axis: "row"|"col", op: "insert"|"delete", at, count }` → `CellsChangedResult` with no cells (the whole sheet moved: clients reload it); formulas of the whole workbook follow Excel's rules, one undoable history entry. Merged cells, rules, names, comments, hyperlinks, drawings, tables, charts and pivot tables move with the cells. Refused with 409 only while a filter is on (`structure.filter_active`), when an array formula would be cut (`structure.array_partial`), when content would leave the sheet (`structure.content_overflow`) and on sheets with data tables (`structure.array_formulas`); `engine.not_implemented` on engines without it |
| POST | `/workbooks/{id}/sheet-ops` | optional engine extension (`StructureEngine`): body `{ base_seq, op: "rename"|"visible"|"move"|"add"|"delete"|"copy" (v0.25.0: a copy of `sheet_id`: cells, formulas, formats, merges, row heights and drop-down rules; `name` optional, `to` default right after the source), sheet_id?, name?, visible?, to? }` → `CellsChangedResult` with no cells (the client reloads the workbook): rename rewrites every formula that points at the sheet; delete turns references into `#REF!`; one undoable history entry. Refused with 409 (`sheet.defined_name`, `sheet.charts_or_links`, `sheet.rule_refers`, `sheet.bound_names`, `sheet.chartsheets`, `sheet.has_parts`, `sheet.array_formulas`, `sheet.last_visible`, `sheet.last_sheet`) and 400/422 for bad names (`sheet.bad_name`, `sheet.name_taken`); `engine.not_implemented` on engines without it |
| PUT | `/workbooks/{id}/sheets/{sheet_id}/frozen` | body `{rows, cols}` (0/0 unfreezes; at most 100 rows, 26 columns) → `SheetMeta`; a view setting kept with the workbook, not in the undo history, not yet written into exported .xlsx |
| PUT | `/workbooks/{id}/calendar` | v0.6.0: body `{ calendar: "jalali"|"gregorian"|"hijri" }` → `Workbook`; a view option, no history entry |
| GET/PUT | `/workbooks/{id}/sheets/{sheet_id}/filter` | header filter (AutoFilter): `{filter, hidden}`; PUT body `{filter: spec\|null}`; a view option, no history entry; the spec is kept in the workbook metadata |
| GET | `/workbooks/{id}/sheets/{sheet_id}/filter/values` | `?col&q&limit`: the distinct values of a column for its menu (rows that pass the other columns) |
| GET | `/workbooks/{id}/sheets/{sheet_id}/current-region` | `?r&c`: the block of filled cells around a cell (the range a new filter covers) |
| POST | `/workbooks/{id}/save` | writes a new xlsx version (kind `workbook`, parent = previous version) and bakes history in; returns `FileRecord` |
| POST | `/workbooks/{id}/export` | `{format:"xlsx"|"csv", sheet_id?}` → 202 `Job`; `result_ref` is the file id (`GET /files/{id}/download`, kind `export`); the export `CompatibilityReport` is at `GET /jobs/{id}/compatibility`; csv needs `sheet_id` |
| GET | `/workbooks/{id}/compatibility` | latest report |

## 6. Data Tables

| Method | Path | Notes |
|---|---|---|
| GET/POST | `/workspaces/{id}/tables` | v0.6.2: list; create from `{name, columns, rows}` (≤10 000 rows; larger data comes from a range or file). Needs the real dataops |
| GET | `/tables/{id}` | metadata + columns |
| GET | `/tables/{id}/rows?offset&limit&sort` | `TableRows`; limit ≤ 1000; `sort=-col` for descending |
| POST | `/tables/from-range` | `{workbook_id, range, header_row, dtype_overrides?}` (supports `preview:true` → `TablePreview`, nothing stored); `name?`; a snapshot table whose `source` records the workbook and range |
| POST | `/tables/{id}/to-sheet` | v0.6.3: `{workbook_id, sheet_id, row?, col?, base_seq?}` → `CellsChangedResult`; one undoable history entry; refuses to overwrite non-empty cells (`would_overwrite`); a new sheet is not supported yet |
| POST | `/tables/{id}/export` | v0.6.6: 202 `Job` (like a workbook export); **csv only** (UTF-8 with BOM, text starting with `= + - @` gets an apostrophe, reported at `GET /jobs/{id}/compatibility`); for xlsx use `to-sheet` then export the workbook; parquet is not offered |
| DELETE | `/tables/{id}` | v0.8.0: `?confirm=true` required → 204; removes the table with its history, charts and files. This is how a table that an operation created is undone |
| POST | `/tables/{id}/operations/preview` | `Operation` whose target is `{kind:"data_table", table_id}` → `PreviewResult` |
| POST | `/tables/{id}/operations` | `OperationRequest` → 202 `Job` (result_ref = history seq); writes a new immutable version of the same table; destructive operations need `confirm_destructive`. v0.8.0: an operation with `creates_table` (join, group_aggregate, pivot, unpivot, compare_tables) leaves the source untouched, adds the result as a NEW table of the same workspace named "<operation> — <source>" and returns that table's id as `result_ref`; no history entry on the source |
| POST | `/tables/{id}/undo` | `?base_seq` → `TableChangedResult`; only moves the current-version pointer (nothing is rewritten) |
| POST | `/tables/{id}/redo` | same, forward |
| GET | `/tables/{id}/history` | `HistoryEntry[]`, newest first |

## 7. Operations

| Method | Path | Notes |
|---|---|---|
| GET | `/operations` | list `OperationDescriptor[]` (drives GUI forms) |
| POST | `/documents/{id}/operations/preview` | body `Operation` → `PreviewResult`, no mutation |
| POST | `/documents/{id}/operations` | body `Operation` → `OperationResult` + new `HistoryEntry` |
| POST | `/documents/{id}/pipelines/run` | body `{ pipeline, target }` |

`document_id` is a workbook id or a table id. Destructive operations (descriptor `destructive:true`) require `"confirm_destructive": true` in the body, otherwise the server returns `409 operation_conflict` with a warning describing the impact.

## 8. History

| Method | Path | Notes |
|---|---|---|
| GET | `/documents/{id}/history?cursor` | |
| POST | `/documents/{id}/undo` | |
| POST | `/documents/{id}/redo` | |

## 9. Tools (saved workflows)

| Method | Path | Notes |
|---|---|---|
| GET/POST | `/tools` | v0.6.5: `Tool`; validated statically (known operations, parameters, declared inputs); ≤ 200 per user |
| GET/PUT/DELETE | `/tools/{id}` | v0.8.0: every response carries `version` (1 at creation, +1 per update) and `updated_at`. A PUT body may name the `version` it edited: any other number gives 409 `version_conflict` (`tool.version_conflict`), null skips the check. The definition an update replaces is kept |
| GET | `/tools/{id}/versions` | v0.8.0: the earlier definitions, newest first, each a `Tool` whose `version` is its old number |
| GET | `/tools/{id}/versions/{version}` | v0.8.0: one version (the current one included); 404 for an unknown number |
| POST | `/tools/{id}/run` | `ToolRunRequest {workbook_id, target, inputs, base_seq, confirm_destructive, tool_version?}` (`tool_version`: run exactly the reviewed version, else 409) → 202 `Job` (kind `operation`; `result_ref` = the last history seq). Sheet-range tools on a workbook only; one history entry per step; a run that does not produce plain cell changes is refused before it runs (`tool.unsupported_output`) |
| POST | `/tables/{table_id}/tools/{id}/run` | v0.8.0: `TableToolRunRequest {inputs, base_seq, confirm_destructive, tool_version?}` → 202 `Job` (kind `operation`; `result_ref` = the last history seq of the table). `data_table` tools only; every step writes one table version and one undoable history entry; a failure keeps none; a step that creates a table (`creates_table`) may only be the LAST step: it adds that table in the same transaction as the history entries of the steps before it and `result_ref` is its id; anywhere else it is refused before anything runs (`tool.unsupported_output`) |

## 10. Charts

| Method | Path | Notes |
|---|---|---|
| GET/POST | `/documents/{id}/charts` | v0.6.4: `ChartSpec`; the path decides the document; the source must live in it (sheet range for a workbook, that table for a table); ≤ 50 per document |
| PUT/DELETE | `/charts/{id}` | PUT replaces the spec (same source checks) |
| GET | `/charts/{id}/data` | `ChartData`, computed on demand (needs the real dataops; a table source reads its current version) |
| POST | `/documents/{id}/charts/preview` | v0.7.0: body `ChartSpec`, returns `ChartData` for a chart that is not saved (live preview); same source checks; nothing is stored |
| POST | `/documents/{id}/charts/profile` | v0.7.0: body `ChartProfileRequest` (`source`), returns `ChartProfile`: column facts and suggested charts (optional, editable); needs the real dataops |
| POST | `/documents/{id}/suggestions` | v0.9.0: body `SuggestionRequest` (`source`, optional `columns`, `limit` 1-20), returns `SuggestionResult`: rule based suggestions of operations with parameters filled in (counts only, nothing is applied); needs the real dataops |

## 11. Internal module interfaces (Python)

These are the only cross-module calls. Defined in `contracts/` and imported by `apps/api`.

```python
class WorkbookEngine(Protocol):                      # implemented by packages/engine
    def import_xlsx(self, path: Path, *, file_id: str | None = None) -> tuple[WorkbookHandle, Workbook, CompatibilityReport]: ...
    def import_csv(self, path: Path, options: CsvOptions) -> Workbook: ...
    def get_cells(self, wb: WorkbookHandle, sheet_id: str, window: Window) -> CellWindow: ...
    def apply_cell_edits(self, wb: WorkbookHandle, sheet_id: str, edits: list[CellEdit]) -> Delta: ...
    def apply_delta(self, wb: WorkbookHandle, delta: Delta, inverse: bool) -> None: ...
    def recalculate(self, wb: WorkbookHandle) -> None: ...
    def export_xlsx(self, wb: WorkbookHandle, path: Path) -> CompatibilityReport: ...
    def export_csv(self, wb: WorkbookHandle, sheet_id: str, path: Path) -> None: ...

class OperationExecutor(Protocol):                   # implemented by packages/dataops
    def describe_all(self) -> list[OperationDescriptor]: ...
    def validate(self, op: Operation) -> list[ValidationError]: ...
    def preview(self, op: Operation, ctx: ExecContext, limit: int) -> PreviewResult: ...
    def apply(self, op: Operation, ctx: ExecContext) -> OperationResult: ...
    def run_pipeline(self, p: Pipeline, target: Target, ctx: ExecContext) -> list[OperationResult]: ...

class TableStore(Protocol):                          # implemented by packages/dataops
    def create_from_rows(...); def read_page(...); def sheet_range_to_table(...); def table_to_cells(...)
```
`ExecContext` is the bridge: it gives `dataops` read/write access to sheet ranges through `WorkbookEngine` (passed in by the API), so `dataops` never imports `engine`.

## 11a. Contract v0.2 additions (Phase 2 review; `contracts/` is normative, this section summarizes)

- `POST /auth/login` and `GET /auth/me` return `AuthResult {user, csrf_token}`.
- Mutating document calls take `base_seq` (`CellEditRequest`, `OperationRequest`); a stale value returns `409 version_conflict`.
- `PATCH cells`, `undo`, `redo`, sheet operations return `CellsChangedResult {history_entry, sheet_id, cells}`, where `cells` includes recalculated dependents.
- Max window is 1000 rows x 100 cols (`MAX_WINDOW_*`).
- `GET /operations?locale=fa` returns descriptors; `GET /operations/i18n?locale=fa` returns the flat key->text catalog from `gridora_dataops.catalog(locale)`.
- Export jobs: `Job.result_ref` is a `FileRecord` id, downloaded via `GET /files/{id}/download`.
- `ValidationError.path` is a JSON pointer relative to the root of the Operation (`/params/column`).
- Optional engine extensions (`FormattingEngine`, `StructureEngine`) are feature-detected by `apps/api`.
- User management in v1 is a CLI plus bootstrap-admin env; there are no HTTP admin endpoints.

## 11b. Stable detail codes (v0.4.1)
`ErrorDetail.code` values that clients may rely on, in addition to module sub-codes documented in each module README:
- `too_large_for_history` under top-level `operation_conflict` (HTTP 409): an in-place sheet write would exceed the 200,000-cell history cap. The UI should offer "convert this range to a Data Table" (Data Tables have no such cap).

## 12. Versioning

Breaking changes bump `/api/v1` → `/api/v2`. Operation param schemas carry `schema_version`; migration functions live beside each operation.
