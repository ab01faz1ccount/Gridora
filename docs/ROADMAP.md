# Roadmap and module status

Last updated 2026-12-03. This file is the single place that says what is done, what is verified and what remains. Details of what each module does: [REFERENCE.md](REFERENCE.md); measured limits: [LIMITS.md](LIMITS.md).

**History note.** Between 2026-11-27 and 2026-12-02 two long chains of stacked PRs (#87-#104) were merged into each other's branches and never reached `main`. They were integrated into `main` on 2026-12-03 (merge of `agent3/api-new-tables` and `claude/charts-hijri`, with the conflicts against PR #112 resolved); `main` now contains everything listed below. When stacking PRs again, retarget each PR to `main` after its parent merges, or merge the last PR of the chain.

## Status by module (on `main`)

| Module | State | Evidence |
| --- | --- | --- |
| `contracts/` | 0.8.0, Python and TypeScript mirrored | contract tests in CI |
| `packages/engine` | CSV and XLSX import (lazy), edits with undo deltas, columnar access, range snapshots, 419 registered functions (arithmetic, statistics and distributions, finance, text, dates with Jalali/Hijri, lookup, dynamic arrays with spill, LET/LAMBDA family, engineering/base conversion), cell formats (`FormattingEngine`), fill, find, insert/delete rows and columns on plain sheets, frozen panes, header filter, XLSX/CSV export | unit tests, corpus tests on 31 real and 18 hostile files, replay-determinism tests; CI |
| `packages/dataops` | 17 operations with preview and effect summary, pipelines, saved tools, Data Tables (Parquet versions), chart data for bar/line/area/pie/scatter/histogram/box plot/heatmap/treemap/waterfall, Persian search and text folding, Jalali calendar | tests, golden files, benchmarks; CI |
| `apps/api` | Accounts with self-service sign-up and per-account quotas, workspaces, upload, jobs, windows, edits, undo/redo, operations, Data Tables with history, charts, saved tools, save, export, calendar setting, frozen panes, filter, find, fill, format, row/column structure | API tests on stub and real engine; CI |
| `apps/web` | Sign-in/sign-up/account, home page (new file, upload, recent files), workspaces, import with compatibility panel, virtualised RTL grid, editing, copy/paste, undo/redo, history panel, conflict banner, format toolbar, Find, header filter, freeze panes, insert/delete rows and columns, column resize, fill handle, Ctrl multi-selection, task bar and operation panel (search, generated form, preview, confirm, Undo), Data Table panel, chart panel and full-screen chart page, saved-tool panel with tool builder, save/export with report, Jalali/Gregorian/Hijri calendar and digit-set preferences, light/dark theme | unit and component tests; real-browser scripts in `apps/web/e2e` |
| `deploy/` | Compose stack with real engine, backup and restore, TLS guide, runbook | smoke, backup and restore scripts; `deploy-stack` workflow |

Documentation that exists: [ADMIN_GUIDE.md](ADMIN_GUIDE.md), [USER_GUIDE.fa.md](USER_GUIDE.fa.md), [UX_SPEC.md](UX_SPEC.md), [REFERENCE.md](REFERENCE.md).

## Integrated on 2026-12-03

- **Charts** (PRs #88, #90, #92, #94, #97-#100, #103, #112): layered chart engine; renderer on a pure layout layer (empty values are gaps, not zeros; stacked and 100 %; horizontal bars; donut; notes about what was left out); the guided **Chart Builder** with live preview and column profile; **histogram, box plot, heatmap, treemap, waterfall**; Hijri date axes; charts of Data Tables; the full-screen chart page (looks, value labels, legend); every category keeps its label (labels turn, the chart scrolls sideways).
- **Tools and operations** (PRs #86, #87, #89, #91, #93, #96, #101, #102, #104): saved tools on Data Tables, multi-input steps and table inputs, tool versions with optimistic concurrency and input defaults, keep rules for `remove_duplicates`, operations `map_values` and `compare_tables` (17 operations in total), table-making operations through the API, audit fixes (joins on long ids, Jalali dates, `computed_column` rounding, 15-digit comparison, English month names), 1M/3M-row benchmark.
- Resolution notes: the full-screen button was re-added to the new chart list; kinds without a "look" (histogram, box plot, heatmap, treemap, waterfall) hide the look selector on the chart page.

- Drop-down lists (data validation): read, make, undo, export (contract 0.15.0).
- Formula audit: typed numbers among formulas, inconsistent formulas, text numbers a SUM skips (contract 0.14.0).
- Named versions and a cell's change log (contract 0.13.0).
- Join diagnostics: unmatched rows and the setting that would match them (contract 0.12.0).
- Merged cells: read, unmerge-and-fill in the Data health panel, undoable (contract 0.11.0).
- Cell explanation: "Why this error?" and "Explain cell" (contract 0.10.0). See [PROBLEMS_PLAN.md](PROBLEMS_PLAN.md) P2.

## Remaining work that does not need the owner

### Interface
1. Chart page: edit a chart with the Chart Builder instead of the short settings form; Data Table charts from the Data Table panel.
2. Conditional formatting, borders, merged cells, row heights, whole-column formats, theme/indexed colours in the grid. Today these are read from XLSX, kept byte for byte, and not editable or shown.
3. Data validation (drop-down lists) is only preserved from files, not creatable.
4. Pivot table as a drag-and-drop screen (the `pivot` operation exists).
5. Paste fidelity: shift relative references in pasted formulas; convert pasted date text to dates.
6. Keyboard help, density setting, automated accessibility checks (axe) in the scripted browser run.
7. Cross-browser scripted checks (Chromium and WebKit besides Firefox) in CI.
8. Suggestions, first slice done ("Data health" panel, rules R1-R10, contract 0.9.0). Still open: fuzzy names, dismissal, corpus evaluation, chart suggestions in the same panel. The broader plan to solve the common Excel problems is in [PROBLEMS_PLAN.md](PROBLEMS_PLAN.md).

### Engine
9. `SUBTOTAL` for rows hidden by an AutoFilter; `A1#` spill references.
10. Faster export after a bulk write (22 s for 100,000 rows) and progress/cancel for long engine calls.
11. Row/column insert and delete is refused (409 `structure.*`) on sheets with merged cells, filters, validation, conditional formats, tables, drawings, comments, hyperlinks, array or spilled formulas, and in workbooks with charts, pivot tables or defined names pointing at the sheet.
12. Process-level import isolation so hostile parsing cannot take the API down.
13. Members of multi-cell array formulas and data tables are read-only.
14. Formula gaps: `LINEST`, `LOGEST`, `FORECAST.ETS`, `F.TEST`, `RANDARRAY`, complex-number functions (`IM*`, `COMPLEX`), Bessel functions, regular-expression functions, `ISFORMULA`, `FORMULATEXT`, `GETPIVOTDATA` and cube functions, `TABLE()`.

### API and operations
15. Columnar methods in the API context so large sheet ranges take the fast path.
16. Pagination for list endpoints; progress for jobs; cancelling a running import.

### Quality, security, operations
17. Split the slow corpus tests into their own CI job.
18. More hostile-file fuzzing for the package layer and formula parser.
19. Performance work from [LIMITS.md](LIMITS.md): memory per formula cell (8-12 KB), first recalculation of large imports.
20. Real-time collaboration and sharing between users are not offered in v1.

## Remaining work that needs the owner

| Item | Why it needs you |
| --- | --- |
| Run `docker compose up --build` on a real machine and report any error | Only a real install proves the guide works |
| Hands-on test of the interface with real Persian files and non-expert users, following [UX_SPEC.md](UX_SPEC.md) §12; write findings in `docs/UX_TEST_1.md` | Judging layout, wording and speed is yours |
| Open exported `.xlsx` files in real Excel and report any repair prompt | Only Excel itself is the oracle |
| A real Persian workbook with right-to-left sheet view and a real 100,000-row Excel file | The corpus has an Arabic RTL workbook and synthetic large files only |
| Decide terminology: «خانه» or «سلول», «محدوده» ([I18N_SPEC.md](I18N_SPEC.md)) | Product wording |
| Decide the open questions in `SUGGESTIONS.md` §8 | Product behaviour |
| Decide Jalali input: date picker in cells, or display conversion only | Product behaviour |
| Test with a screen reader; test Safari and Chrome by hand | Needs real devices |
| Rotate the GitHub App private key that was pasted in chat, and remove the App's access when development ends | Account security |

## Verification rules

A feature is "supported" only when a test proves it. The corpus manifest (`corpus/manifest.json`) and the engine's compatibility registry are the record of what was checked; Excel itself has not been used as an oracle yet.
