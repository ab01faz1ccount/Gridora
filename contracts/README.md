# contracts/

Normative shared types and module interfaces. Every module imports from here; nothing else defines what travels between the engine, dataops, the API and the web app. Current version: see `CONTRACT_VERSION` in `python/gridora_contracts/models.py`.

- `python/gridora_contracts/models.py` — pydantic v2 data models (mirrors `docs/DATA_MODEL.md`).
- `python/gridora_contracts/protocols.py` — `WorkbookEngine` and its optional extensions, `OperationExecutor`, `TableStore`, `ExecContext`, `BlobStore`.
- `typescript/index.ts` — the same types for the web app.
- `python/tests/` — contract tests; keep green.

Rules: the Python and TypeScript files stay in sync; a change touches both, plus `docs/DATA_MODEL.md` and `docs/API_CONTRACTS.md` when a shape changes. Changes are additive within a minor version (new optional fields and protocols); a removal or rename is a major change and needs an ADR in `docs/DECISIONS.md`. Error codes are added, never renamed.

Install for local development: `pip install -e contracts/python`. Run tests: `pytest contracts/python/tests`.

## Changelog
- **0.2.0** — first Phase 2 set (ADR-010): `file_id` on imports, `close`, optional `FormattingEngine` / `StructureEngine`, `extra_targets`, `CellsChangedResult`, window cap 1000 x 100.
- **0.3.0** — `export_csv` returns a `CompatibilityReport`.
- **0.4.0** — `DataTableTarget.version`; optional `ColumnarExecContext`; `RangeSnapshotDelta` and `BlobStore`.
- **0.4.1** — optional `ColumnarEngine`; history size limit reported as `operation_conflict` with detail `too_large_for_history`.
- **0.5.0** — `others` on `CellPatchDelta` / `CellsChangedResult` (edits that change other sheets).
- **0.6.x+** — `gridora_contracts.persian`: the single Persian/Arabic text fold shared by engine and dataops (no schema change).
- **0.6.x** — calendars (`Workbook.calendar`, `DateColumns`, optional `CalendarEngine`), saved tools, charts, Data Table history (see `docs/API_CONTRACTS.md` and ADR-016).
- **0.7.0** — chart upgrade, additive only: `ChartSpec.filters/sort/limit/time/series_by`, `ChartOptions.stack/orientation/labels/nulls/donut`, `ChartSeries.aggregate` gains `count_distinct` and `median`, `ChartData.categories_kind/labels/notes/meta`, `ChartNote`. Specs saved before 0.7.0 load unchanged.
- **0.8.0** — multi-input pipeline steps: `PipelineStep.extra_targets` / `extra_target_inputs`, `ToolInput.kind = "table"`, and `OperationDescriptor.extra_inputs` / `creates_table` / `sheet_output` (additive; lets `join` run inside pipelines and saved tools).
- **0.8.0 (cont.)** — `TableToolRunRequest` (`POST /tables/{id}/tools/{tool_id}/run`): saved tools on Data Tables.
- **0.8.0 (cont.)** — saved-tool lifecycle: `Tool.version` / `updated_at` (optimistic concurrency on PUT, readable history via `GET /tools/{id}/versions`), `ToolInput.default`, `tool_version` on both run requests.
- **0.8.0 (cont.)** — `TableCreatedResult` (a table-making operation on a workbook answers with the new table, not a history entry); `DELETE /tables/{id}`; `result_ref` of a table operation / table tool run is the new table's id when the operation creates one.
- **0.20.0** — borders: `BorderEdge`, `BorderChange` (presets all/outer/top/bottom/left/right/inside/none), `FormatChange.borders`, `StyleInfo.border_left/right/top/bottom`; the engine reads the file's borders and writes new ones to `<borders>`.
- **0.29.0** — `PageItemsDelta` (`kind: "page_items"`): shapes, text boxes and sparklines are undoable history entries. The API applies it itself; engines never receive it.
- **0.28.0** — `PasteFormatRequest`: copy the look of a source range onto a target range, cell by cell (route `paste-format`; engine extension `paste_formats`).
- **0.27.0** — `CellPatchDelta.arrays_removed`: array-formula ranges a cell edit replaced; undo restores them as arrays (redo replaces them again).
- **0.26.0** — `FormatRequest.extra`: more ranges, each with its own `FormatChange` (a table's header, banded rows, total row), formatted in the same single history entry; they must not overlap.
- **0.25.0** — `SheetOpRequest.op` gains `"copy"` (a copy of a sheet in the same workbook; one undoable history entry).
- **0.24.0** — `FileComment`, `FileExtras` (comments and external-workbook links of an opened xlsx, read only), `GET /workbooks/{id}/file-extras`, optional `FileExtrasEngine.get_file_extras`.
- **0.23.0** — `ChartSpec.origin`: the part name of the opened xlsx's chart that one of our charts was made from (that chart is not drawn again beside it).
- **0.22.0** — charts and pivot tables inside an opened xlsx file: `ObjectAnchor`, `ExcelChart`, `ExcelPivot`, `SheetObjects`, `GET /workbooks/{id}/sheets/{sheet_id}/objects`, optional `SheetObjectEngine.get_sheet_objects`. Read-only: the file's own parts stay byte-for-byte. Also `ChartPlacement` / `ChartSpec.placement`: where one of our charts is drawn on a sheet (cell + offset + size in px).
- **0.21.0** — sheet list: `SheetOpRequest` (rename / show-hide / move / add / delete a sheet), `POST /workbooks/{id}/sheet-ops`; carried by the existing optional `StructureEngine.apply_structure_change` as `change.type == "sheet_op"` and recorded as a `sheet_structure` delta.
- **0.19.0** — read-only share links: `ShareLink`, `ShareCreated`, `CreateShareRequest`, `SharedWorkbook`; owner routes `POST/GET /workbooks/{id}/shares`, `DELETE /workbooks/{id}/shares/{share_id}`; public routes `GET /shared/{token}` and `GET /shared/{token}/sheets/{sheet_id}/cells` (no sign-in, the token is the credential).
- **0.18.0** — row heights: `SetRowHeightsRequest`, `SheetMetaDelta.what = "row_heights"` with `rh_before`/`rh_after`, optional engine extension `RowHeightEngine` (`get_row_heights`, `set_row_heights`), `GET /workbooks/{id}/sheets/{sheet_id}/row-heights`, `PUT` the same path.
- **0.17.0** — merging cells: `MergeRequest`, `CellPatchDelta.merges_added`, optional engine extension `MergeMakerEngine.merge_cells`, `POST /workbooks/{id}/sheets/{sheet_id}/merge`.
- **0.16.0** — conditional formatting: `ConditionalFormat`, `ConditionalFormatList`, `SetConditionalFormatRequest`, `ConditionalLook`/`CellLook`, `SheetMetaDelta.what = "conditional_formats"` with `cf_before`/`cf_after`, optional engine extension `ConditionalFormatEngine` (`get_conditional_formats`, `set_conditional_formats`, `conditional_look`), `GET/PUT /workbooks/{id}/sheets/{sheet_id}/conditional-formats`, `GET .../conditional-look`.
- **0.15.0** — data validation: `Validation`, `ValidationList`, `SetValidationRequest`, delta kind `sheet_meta` (`SheetMetaDelta`, undo swaps before/after), optional engine extension `ValidationEngine` (`get_validations`, `set_validations`), `GET/PUT /workbooks/{id}/sheets/{sheet_id}/validations`.
- **0.14.0** — formula audit: `AuditIssue`, `AuditResult`, optional engine extension `FormulaAuditor.audit_sheet`, `GET /workbooks/{id}/sheets/{sheet_id}/audit` (additive, read only).
- **0.13.0** — named versions: `VersionMark`, `VersionMarkRequest`, `VersionRestoreRequest`, `CellChange`, `CellHistory`; `POST/GET /documents/{id}/versions`, `DELETE /documents/{id}/versions/{vid}`, `POST /documents/{id}/versions/{vid}/restore` (a new undoable history entry, never a rewrite), `GET /workbooks/{id}/sheets/{sheet_id}/cells/{r}/{c}/history` (additive).
- **0.12.0** — `Warning_.params` (optional numbers/words so the screen can say a warning in its own language; `option` + `value` name a setting that would help). Join explains its unmatched rows.
- **0.11.0** — merged cells: `MergeList`, `UnmergePlan`, `UnmergeRequest`, optional engine extension `MergeEngine` (`get_merges`, `unmerge_plan`, `unmerge`), `CellPatchDelta.merges_removed`, `GET /workbooks/{id}/sheets/{sheet_id}/merges`, `POST /workbooks/{id}/sheets/{sheet_id}/unmerge` (additive).
- **0.10.0** — cell explanation: `CellExplanation` / `ExplainRef` / `ExplainCause`, optional engine extension `FormulaExplainer.explain_cell`, `GET /workbooks/{id}/sheets/{sheet_id}/cells/{r}/{c}/explain` (additive, read only).
- **0.9.0** — rule based suggestions: `SuggestionRequest` / `Suggestion` / `SuggestionResult`, optional executor extension `Suggester.suggest(req, ctx)`, `POST /documents/{id}/suggestions` (additive; counts only, never cell values, nothing is applied).
