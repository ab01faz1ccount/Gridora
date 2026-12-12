# Gridora — Architecture Decision Records

Format: Context · Decision · Consequences. Status: Proposed → Accepted (after owner review).

## ADR-001 — Modular monolith, no microservices
**Context:** Single internal deployment, small team of agents, need for clean boundaries.
**Decision:** One FastAPI process importing `engine` and `dataops` as Python packages with typed interfaces.
**Consequences:** Simple deployment and debugging. Packages can be split into processes later because they sit behind interfaces. Status: Proposed.

## ADR-002 — Interface-first module boundaries
**Decision:** `WorkbookEngine`, `OperationExecutor`, `TableStore` Protocols in `contracts/`; modules never import each other; `ExecContext` bridges data access.
**Consequences:** Parallel development; stub implementations enable early UI work. Status: Proposed.

## ADR-003 — Spreadsheet engine: own package layer, evaluated formula backend (part 1 Accepted; part 2 Pending)
**Context:** Need OOXML fidelity and formula evaluation. Candidates are young projects; README claims are unverified.
**Decision (provisional):** Build the OOXML package/preservation layer ourselves behind `WorkbookEngine`. Run a time-boxed Phase 2 spike on IronCalc (and GridCraft/Gridline for ideas) to decide whether to bind a Rust formula/XLSX core via PyO3/maturin or a JSON-RPC subprocess. No Rust until the spike shows a measurable benefit.
**Consequences:** No dependency on a single external project. Decision is revisited with data. Status: Proposed, pending spike.

## ADR-004 — Server-authoritative workbook, windowed transport
**Decision:** Workbook lives in the backend; the browser fetches viewport windows and sends edits as operations.
**Consequences:** Handles ~100k rows without shipping whole sheets; requires session-cached working copies. Status: Proposed.

## ADR-005 — History via operations with inverse deltas
**Decision:** All edits are Operations; each yields a Delta enabling undo/redo. Table edits create immutable versions (undo = pointer swap).
**Consequences:** Same mechanism powers history and reusable workflows. Status: Proposed.

## ADR-006 — Data Tables stored as versioned Parquet, queried with Polars/DuckDB
**Decision:** Parquet files per version, metadata in Postgres. Polars for transformations; DuckDB only for SQL-shaped work (joins, aggregates over Parquet).
**Consequences:** Fast, simple, no data in Postgres rows for large tables. Status: Proposed.

## ADR-007 — Reusable workflows are saved parameterized pipelines (no scripting in v1)
**Decision:** A Tool is a Pipeline plus named inputs. No user scripting or expression language beyond a GUI expression builder.
**Consequences:** Safe by construction; scripting can be added later behind the same interface. Status: Proposed.

## ADR-008 — Local accounts first
**Decision:** argon2id local accounts and server-side sessions; LDAP/OIDC later.
**Consequences:** Works offline in any network. Status: Accepted — owner confirmed local accounts are enough for v1.

## ADR-009 — Persian-first UI with RTL
**Decision:** All UI strings go through i18n from day one; layout is RTL-aware (logical CSS properties); the grid supports RTL sheets. Locale handling for Jalali dates and Persian digits is scoped in Phase 2.
**Consequences:** Affects grid component design early, which is cheaper than retrofitting. Status: Accepted.

## ADR-010 — Contract v0.2 (Phase 2 review outcome)
**Decision:** Accept the agents' CONTRACT_CHANGE proposals as recorded in the Phase 2 review (in git history): typed `read_range`/value-only `write_range`, `extra_targets` on Operation, `validate(op, ctx?)`, `chart_data`/`validate_tool`/`bind_tool`, versioned `read_page`, `close`, `file_id`, optional `FormattingEngine` and `StructureEngine`, request/response models with `base_seq`, window cap 1000x100, three more error values. Real modules export fixed factory functions.
**Consequences:** Python and TypeScript contracts bumped to 0.2.0. Agents rebase before coding. Status: Accepted.

## ADR-011 — Import isolation deferred to Phase 4
**Context:** the platform module planned imports in a ProcessPool with resource limits, but an in-memory `WorkbookHandle` cannot be returned from another process.
**Decision:** v1 imports in a worker thread under the engine's own budgeted limits plus a timeout. Phase 4 adds process isolation using an engine-defined snapshot format (the engine module proposes it in the engine plan revision).
**Consequences:** Hostile-file safety in v1 relies on the engine's limits; this is stated in the README and SECURITY_MODEL. Status: Accepted.

## ADR-003 update (after the engine spike, the engine module report E2)
**Part 1 — Accepted:** Gridora owns the OOXML package layer (unknown parts preserved byte-for-byte). Neither IronCalc nor openpyxl preserves unknown parts, so option D (wrap one library) is rejected.
**Part 2 — Accepted 2026-11-20 (owner): option C, staged pure Python.** (Was pending: formula core A: bind IronCalc, B: subprocess, C: own pure-Python.) Evidence: `docs/FORMULA_EVIDENCE.md`. The test workbooks are only tests; the function set is broad, not limited to what they use. Original text of the pending state: Not decided because the evidence is incomplete: no source build of IronCalc, no change-diff test for dependents, spill untested, no real Excel files. The decision is needed at E7; nothing in E3–E6 depends on it. Gate: the engine module completes the four open items in SPIKE_REPORT section 1.4 and the owner supplies real Excel files.

## ADR-012 — Polars only for v1; DuckDB not adopted
**Context:** the dataops module's M0 spike measured 100k-row join/group/pivot/decimal in both engines (1-core sandbox, small scale).
**Decision:** Polars only. No `duckdb` dependency. Revisit only if a measured case (for example a join larger than memory) fails with Polars.
**Consequences:** One set of null/type/order semantics. The spike did not test out-of-core data or multi-core machines. Status: Accepted.

## ADR-013 — Contract v0.3.0
**Decision:** `export_csv` returns a `CompatibilityReport` (CC-9) so neutralized or unencodable cells are never silent. Snapshot protocol (CC-10) deferred to Phase 4. The 200,000-cell per-patch cap (CC-11) is enforced by both the engine when building deltas and `apps/api`.
**Consequences:** the engine module and the platform module update implementations and stubs. Status: Accepted.

## ADR-014 — Columnar sheet access and large-range history (contract v0.4.0)
**Context:** the dataops module's benchmarks (`packages/dataops/BENCHMARKS.md`) show the cell-by-cell adapter costs about 7 microseconds per cell, and CC-11 caps a `cell_patch` at 200,000 cells. A 100k x 20 sheet is 2,000,000 cells, so no in-place operation (sort, dedupe) could run on a sheet at the product's own size target. Data Tables are not affected (0.04 to 1.0 s at 100k rows).
**Decision (two steps, both additive and optional):**
1. **Columnar path (now).** Optional `ColumnarExecContext`: `read_range_columnar` / `write_range_columnar` exchange `ColumnarRange` (plain Python column lists, typed fast paths, exact `mixed` fallback; `has_formulas` forces the row-major path). dataops feature-detects it and keeps the row-major path as fallback. Removes the pydantic-per-cell cost.
2. **Range snapshot delta (after engine E5).** Reserved `RangeSnapshotDelta` plus `BlobStore`: before/after contents of a large range are stored as compressed, engine-versioned blobs; undo restores the blob. The 200,000-cell cap stays until an engine produces this delta; then it is lifted (new decision).
Also: `DataTableTarget.version` (apps/api passes the current pointer, fixing the "highest version" ambiguity after undo) and `sheet_range_to_table(name=...)`.
**Consequences:** Nothing existing changes. A fake context in dataops can implement the columnar protocol immediately. The real engine implements both after E5 (value edits and deltas) and E4 (reading). Status: Accepted. Not measured on the real engine yet; the gain is expected, not demonstrated.

## ADR-015 — ColumnarEngine accepted; long whole-sheet work; import isolation stays Phase 4 (contract v0.4.1)
**Context:** the engine module finished E5 and measured: lazy XLSX open 0.85 s at 100k x 20, but a full parse of every row costs 11 to 13 s (about 27 s counting contract `Cell` objects). Any whole-sheet operation (recalculation, convert to table, in-place sort) pays this.
**Decisions:**
1. CC-12 **accepted** as the optional `ColumnarEngine` protocol (contract 0.4.1). Build order: E6 (export), then E5b-1 (columnar), then E5b-2 (snapshot deltas, codec profile R only).
2. **Codec profile W (whole-workbook snapshot for import isolation) is not built before Phase 4.** One codec and container, two profiles, as the engine module proposed; only profile R is in scope now. The tension the engine module found (isolation means parsing in a worker, and a 100k x 20 parse takes 11 to 13 s) is real; the thread-based import of ADR-011 stands for v1 and the numbers go into the Phase 4 decision.
3. **Whole-sheet work runs as a job with progress**, never inside a request. the engine module proposes how long engine calls report progress and can be cancelled (CC-13); the platform module's job runner consumes it.
4. **History limit error:** top-level `operation_conflict` plus detail code `too_large_for_history` (what apps/api already does). The engine's `validation_failed` with a reason is aligned to this.
5. **ADR-003 part 2 (formula core) is still pending** and E7 stays blocked. Gate: E6 merged, owner-supplied real Excel files measured, and the full-parse time of those files known. If a real 100k x 20 file needs more than 30 s to parse in pure Python, the Rust-core option is brought back for a decision before any formula work.
**Consequences:** A dataops run on large sheets still waits for E5b; until then large sheet operations return `too_large_for_history`. Status: Accepted.


## ADR-016 — Formula core, calendars and contract v0.5.0 (E7)
**Context:** Owner approved ADR-003 part 2 (staged pure Python) and decided that the calendar basis is Jalali (Persian), with date columns detected automatically and a switch to Gregorian or Hijri.
**Decisions:**
1. **Formula engine** (`gridora_engine.formula`, `gridora_engine.calc`): tokenizer + Pratt parser → AST; tree-walking evaluator with Excel coercion and comparison rules, implicit intersection and array broadcasting; about 400 functions (math, statistics and distributions, text, date, lookup incl. XLOOKUP/dynamic arrays, financial, engineering, database, LET/LAMBDA family). Dependency graph with iterative SCC ordering; circular cells keep their cached value and are reported; volatile functions recalculate on every recalculation; shared formulas are un-shared when a member is rewritten; structured table references are resolved per formula cell; array formulas are evaluated over their range. Verified against Excel's cached values (private payroll workbook 6,806/6,806; public corpus about 99%; known gaps below).
2. **Calendar mode** (`create_engine({"calendar": "jalali" | "gregorian" | "hijri"})`, default `jalali`; `Engine.set_calendar` switches and recalculates). Storage stays the Excel serial. The mode decides how DATE, YEAR, MONTH, DAY, EDATE, EOMONTH, DATEDIF, DATEVALUE/VALUE and TEXT date codes read and write (year, month, day), including Persian month and weekday names. `JYEAR/JMONTH/JDAY/JDATE` and `HYEAR/HMONTH/HDAY/HDATE` work in every mode. A text year of 1200..1600 reads as Jalali and 1700+ as Gregorian. Jalali uses the 33-year arithmetic rule (correct for about 1300..1500), Hijri the tabular civil calendar (can differ one day from moon sighting). `Engine.detect_date_columns` finds date columns (date-formatted numbers, or text that looks like a date).
   **Consequence:** with a non-Gregorian mode, results of date functions differ from Excel's; the export report says so (`formula.calendar_mode`). The corpus oracle runs with `gregorian`.
3. **Contract v0.5.0** (additive): an edit can change cells on other sheets (cross-sheet dependents). `CellPatchDelta.others` and `CellsChangedResult.others` carry `SheetPatch` entries for those sheets; undo/redo restores them. `others` defaults to empty, so dataops and old clients are unaffected. **apps/api and apps/web must apply `others`** (not yet done; follow-up).
4. **Export:** newer functions are written with Excel's `_xlfn.` / `_xlfn._xlws.` prefix; array formulas keep `t="array" ref=`; `fullCalcOnLoad` stays set after edits. The report lists formulas Gridora could not recalculate (`xlsx.cached_values_stale`, `formula.unsupported_function`, `formula.circular`).
**Known gaps:** perverse number-format cases (Apache POI NumberFormatTests, literals mixed into fraction patterns), SUBTOTAL(10x) hidden-row filtering, data tables (kept as saved), spill ranges beyond the anchor of dynamic-array results typed into a single cell, GETPIVOTDATA/cube/web functions, ROMAN simplified forms, multi-variable TREND/GROWTH, full typing of the evaluator modules under mypy (a scoped relaxation is configured). Status: Accepted.


## ADR-017 — Formulas typed here use array semantics (implicit intersection)
**Date:** 2026-12-02. **Status:** Accepted.
**Context:** In an xlsx file a plain formula means "implicit intersection": a bare range where one value is expected is cut down to the cell in the same row or column, otherwise `#VALUE!`. Excel 365 changed typing, not the file format: a typed formula is evaluated as an array, so `=SUM(B2:B5*2)` works, and Excel writes such formulas that need it into the file as array formulas. Gridora used the file meaning for typed formulas too, so `=SUM(B2:B5*2)` gave `#VALUE!` and `=SUM(IF(B2:B5>1,…))` was silently wrong.
**Decision:**
1. Formulas **as imported** keep the file's meaning (plain: intersect; `t="array"`: no intersection).
2. A formula **written here** (typed, pasted, redone) is evaluated both ways when it contains a multi-cell range. If the results are equal it stays an ordinary formula; if they differ it is evaluated with array semantics and exported as a single-cell array formula (`t="array" ref="A1"`, the `{=…}` of Excel). Ordinary typed formulas such as `=SUM(A1:A10)` therefore stay ordinary in the file.
3. Single-cell array formulas of a file are ordinary editable formula cells that evaluate with array semantics (they were read-only before). Members of multi-cell array formulas and data tables stay read-only.
4. The mark is derived from the formula text and from whether the cell differs from the file, not stored in the history, so undo, redo and a round trip through export and import give the same meaning.
**Consequences / known limits:** a typed formula whose result is several cells (for example `=B2:B5*2` meant to spill) shows only its first value, as a single-cell array formula does in Excel; only the dynamic-array functions (`FILTER`, `UNIQUE`, `SORT`, …) spill. Sheets with such formulas refuse row/column insertion and deletion (`structure.array_formulas`) like other array formulas. Formulas written in bulk by data operations keep the plain meaning.


## ADR-018 — Special cells, text boxes and prices from links live beside the cells (2026-12-12)
**Date:** 2026-12-12. **Status:** Accepted.
**Context:** The owner asked for drop-down and tick-box cells, free text on the sheet, and cells that take their price from a web address. None of them is a cell value, and the engine has no model for Excel's form controls, drawings or hyperlinks.
**Decisions:**
1. **Tick box = a two-item list rule** whose `prompt_title` is `gridora:check`. The cell holds one of the two texts, so a downloaded file is a normal Excel drop-down with real text, and nothing needs a new contract type. Excel ignores a prompt title that has no prompt text.
2. **Text boxes** are stored in the workbook's `meta_json` (`text_boxes`), anchored to a cell with a pixel offset, outside the cell history and the `.xlsx`. Writing DrawingML shapes needs engine support for drawings and is not done yet.
3. **Price links** are stored in `meta_json` (`price_links`); the cell holds the price in rial as an ordinary number, so printing, sums and export work. The link follows row/column changes and their undo/redo (`adjust_dimensions`). The alternative, an Excel hyperlink on the cell, is the better file format and is the likely next step once the engine reads and writes hyperlinks.
4. **Rial is the stored unit.** A page that shows toman is multiplied by 10; a page that does not name the unit makes the app ask once (`price.unit_unknown`).
5. **Typed `0123` and 16+ digit numbers stay text** in the grid (`parseInput`), because turning them into numbers silently destroys ids, phone numbers and card-like codes.
6. **Printing is done in the browser** (a built HTML table through a hidden frame and `@page`) instead of in the engine, so the same dialog works for the sheet and the chart and the paper settings are the browser's own.
7. **Every PR is based on `main`.** Stacked PRs were merged into their parents and never reached `main` twice (#126-#128, #131-#133, #135-#137).
**Consequences:** text boxes and price links are not in downloaded files (links) or at all (boxes); the price fetch adds a server-side outbound request, so it is guarded (SECURITY_MODEL.md) and adds `beautifulsoup4` and `httpx` to the runtime image.
