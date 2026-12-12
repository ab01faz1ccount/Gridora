# Plan: solving the problems people have with Excel

Source: the owner's list "Excel User Problems and Opinions" (2026-12-03). Everything except real-time collaboration and
multi-user access (planned for later) is in scope. Rule for every item: **rule based, no AI, nothing is applied without the
person's click, every change goes through the normal preview and can be undone.**

Each phase ends in something the person can use, has its own tests, and keeps the boundaries (contracts first, dataops and
engine never import each other, apps/api wires them). Order = value for a non-expert divided by effort.

## P1. Data health: "what is wrong with my file?" (DONE except chart suggestions)
Pain: dirty data is the biggest time sink (spaces, text numbers, mixed dates, duplicates, Arabic letters, mixed digits).
- Done (contract 0.9.0): `Suggester.suggest`, `POST /documents/{id}/suggestions`, rules R1-R10 of `SUGGESTIONS.md`
  (duplicates, spaces, Arabic ی/ک, mixed digits, numbers as text, dates as text, Jalali text dates, fill-down, delimited,
  first/last name), the "Data health" panel, a suggestion opens the usual operation form with parameters filled in.
- Done after the first slice: rule R11 `similar_spelling` (one-letter variant of a much more common spelling, guarded for short names, numbered names and equally common spellings), hide a suggestion (remembered per file in the browser), a "Data health: n" button on the task bar for sheets up to 200,000 rows, and an evaluation corpus (`tests/test_suggest_corpus.py`: 11 messy tables, hit rate in the top 3 must stay at 90% or more; 5 tidy tables must get nothing).
- Left: chart suggestions in the same panel (the Chart Builder already shows them), unit-aware numbers ("1,200 تومان"), more real files in the corpus.
- Original list: (a) near-duplicate names (normalised key + edit distance, Persian-aware) as `fuzzy_names`; (b) unit-aware numbers
  ("1,200 تومان"); (c) dismiss and remember per browser; (d) a small badge on the task bar after import ("5 things to check");
  (e) a corpus of messy Persian tables with expected top-3 operation, report the hit rate; (f) chart suggestions in the same
  panel (the column profile of the Chart Builder is reused).
- Done when: on the corpus the right operation is in the top 3 for at least 80% of cases and wrong chips stay under 1 per 5
  selections on clean data.

## P2. Formula errors in plain words (DONE, first version)
Done (contract 0.10.0): `engine/explain.py`, `FormulaExplainer.explain_cell`, `GET /workbooks/{id}/sheets/{sheet_id}/cells/{r}/{c}/explain`, a "Why this error?" button on the task bar for an error cell and an "Explain cell" entry in the feature menu. The panel gives the error in plain words, the likely reasons (error that comes from another cell and where it started, divide by empty/zero, text that looks like a number and why, text in a calculation, unknown function or name, deleted reference, lookup that fails because of a space, Arabic letters or text-vs-number, or because the value is not in the list), a fix for each, the functions with a one-line description (about 70) and what the formula reads. Left: a sentence-by-sentence rendering of nested formulas, precedents/dependents of any cell, causes for SUMIF/INDEX style functions, the cause lists of #SPILL! and #NUM!.
Pain: `#REF!`, `#N/A`, `#VALUE!` say nothing; nobody can follow a long formula.
1. Engine: expose the error kind and, where the engine knows it, the cause (which reference is missing, which lookup value is not
   found, which operand is text) without changing results.
2. Web: a cell with an error shows a short Persian explanation and the usual fixes (a card under the formula bar and a tooltip).
3. "Explain this formula": a template renderer over the parsed formula (functions have a catalogue sentence) in Persian/English.
4. "Where does this come from / what uses this": precedents and dependents of the selected cell (the engine already has the graph).
- Done when: every error kind has a tested explanation, and a 5-function nested formula reads as sentences.

## P3. Merged cells (DONE, first version)
Done (contract 0.11.0): the engine reads every `<mergeCell>` into the sheet state, `MergeEngine` (`get_merges`, `unmerge_plan`, `unmerge`), `GET .../merges`, `POST .../unmerge` and a card "Unmerge cells" at the top of the Data health panel. Unmerging copies each top-left value into the cells it covered and removes the merge as ONE history entry (`CellPatchDelta.merges_removed`): undo brings the merges and the empty cells back, redo removes them again; export rewrites `<mergeCells>` (the other merges stay, the rest of the sheet is untouched). Left: drawing merged cells in the grid, unmerging a selection only from the grid menu, rows/columns insert and delete right after an unmerge (they ask to save first), "merge cells" as a format action.
Pain: merged cells break sort, filter, pivot and paste. Today they are kept from files but neither shown nor editable.
1. Engine: report merged ranges of a sheet; let the grid draw them.
2. Operation `unmerge_fill` (unmerge and copy the value into every cell, or only fill down), through the normal preview.
3. Import report lists merges and offers the operation; health panel suggests it when a sorted/pivoted range crosses a merge.
- Done when: a file with merged headers becomes a clean table in two clicks, undoable.

## P4. Lookups and joins that explain themselves (DONE, first version)
Done (contract 0.12.0): `dataops/keydiag.py`; the join preview now says how many rows of each table found no match and, for text keys, which setting would have matched them (extra spaces, Arabic/Persian letter variants, capital letters) with a "Turn this on" button that sets it in the form; warnings carry `params` so they are translated; a number-vs-text key mismatch says what to do first. The XLOOKUP/VLOOKUP side is the P2 explanation (same causes). Left: the same diagnosis for `compare_tables` and `map_values`, a list of the unmatched rows themselves (kept out: counts only), number-vs-text as a one-click change of type.
Pain: VLOOKUP returns #N/A and nobody knows why (trailing space, text vs number, ی/ي).
1. `join` and `compare_tables` preview: counts of unmatched rows on both sides plus the likely cause per sample group
   (edge spaces, number-vs-text, Arabic/Persian letters, case), counts only.
2. One-click "make the keys comparable" (clean_text + change_type pre-filled).
3. `XLOOKUP` error explanation from P2 uses the same classifier.
- Done when: the join preview names the reason for at least the four causes above, tested on hand-built cases.

## P5. Versions you can trust (DONE, first version)
Done (contract 0.13.0): table `version_marks` (migration 0011), `POST/GET /documents/{id}/versions`, `DELETE .../versions/{id}`, `POST .../versions/{id}/restore`, `GET .../cells/{r}/{c}/history`; "Named versions" in the History panel and "History of this cell" in the Explain panel. Going back to a version is a NEW undoable history entry built from the steps since then (first "before" and last "after" of every cell touched), possible while the moment is still on the current branch and every step since was a plain cell change on one sheet; otherwise the answer says why (`version.same`, `version.newer`, `version.unreachable`, `version.not_restorable`). Left: going back across structure changes/other sheets/merges, comparing two versions side by side, "who changed this" (there is one user per file today), keeping a saved file per name.
Pain: "final_v7_REAL.xlsx", nobody knows what changed.
1. Named versions ("before cleaning"), restore a saved version as a new history step (never destructive).
2. Per-cell change log: who/when/old value for the selected cell; history panel groups steps by task.
3. Compare two versions (reuse `compare_tables` for tables; a cell diff for sheets).
- Done when: a person can name, compare and restore a version without leaving the file.

## P6. Fewer silent mistakes (DONE, first version)
Done (contract 0.14.0): `engine/audit.py` (`FormulaAuditor.audit_sheet`), `GET .../sheets/{sheet_id}/audit`, and a "formula check" in the Data health panel with Go to cell. It reduces every formula to its shape (references compared by offset, `$` references as they are) and flags: a typed number between formulas of one shape (`hardcoded_number`), a formula unlike its two agreeing neighbours (`inconsistent_formula`), and SUM/AVERAGE/MAX/MIN/COUNT/SUMPRODUCT/MEDIAN over numbers stored as text (`text_numbers_skipped`). Only cells with a neighbour on both sides are judged (headers, totals and block ends are never flagged), each cell is reported once, at most 200 issues, 400,000 cells looked at. Left: one-click fixes (copy the neighbour formula, convert the text numbers), the same check for ranges that end one row early (`SUM(B2:B9)` beside `SUM(B2:B10)` is caught as inconsistent only when neighbours agree), cross-sheet references.
Pain: hard-coded numbers inside formula columns, inconsistent formulas, text numbers in sums.
1. Engine/dataops scan: a typed number inside a column or row of formulas, a formula that differs from its neighbours,
   a SUM that skips text numbers.
2. Reported in the health panel with "go to cell" and a fix (restore the neighbour formula).
- Done when: the three patterns are detected with tests that include false-positive guards.

## P7. Everyday spreadsheet gaps
### P7a Drop-down lists (data validation): DONE, first version
Done (contract 0.15.0): `xlsx/dvxml.py` reads the file's `<dataValidations>` (lazily, from the sheet tail), `ValidationEngine` (`get_validations`, `set_validations`), delta kind `sheet_meta` (undo swaps before/after, replayed from the history), `GET/PUT .../sheets/{sheet_id}/validations`, export that rewrites only that element in the schema's place (the file's other rules are written back as they were). The "Drop-down list" panel makes the selection a list (one value per line, blank allowed or not, own message) or removes it; a list cuts its range out of any rule that covered it; the value bar gets a "Choose from the list" picker on a cell with a list (inline values or cells of the same sheet); a typed value that is not in the list is refused with the rule's message. Left: refusing pasted/filled values, number-range and date rules you can create, lists from another sheet or a defined name, row/column insert after making a list (asks to save first), a picker inside the cell itself.
### P7b Colour rules (conditional formatting): DONE, first version
Done (contract 0.16.0): `xlsx/cfxml.py` reads the file's `<conditionalFormatting>` (lazily, from the sheet tail) and the `<dxfs>` of styles.xml; `ConditionalFormatEngine` (`get_conditional_formats`, `set_conditional_formats`, `conditional_look`); delta `sheet_meta` with `what = conditional_formats` (undo swaps `cf_before`/`cf_after`); `GET/PUT .../conditional-formats` and `GET .../conditional-look`. Simple rules the app makes: greater/less/between/equal/not equal, contains text, duplicate, unique, each with fill, font colour and bold. A new rule goes first and takes its range over from the app's rules; rules it cannot edit (colour scales, data bars, formulas ...) are kept as the file has them and are not drawn. Export writes one element per rule in the schema's place, renumbers priorities, keeps the file's dxfIds and appends new looks to `<dxfs>`. The "Colour rules" panel lists the rules and adds or removes them on the selection; the grid asks for the looks of the rows and columns in view. Left: formula rules, colour scales and data bars you can create, a rule's range edited in place, row/column insert after making a rule (asks to save first), blank cells coloured as Excel does for "less than".
### P7c Merge cells: DONE (contract 0.17.0)
A "Merge cells" button in the format bar merges the selection into one cell and keeps the top-left value. When other cells hold values the server refuses (409 `merge.would_clear`, nothing changes) and the page asks first; one undo brings the merge and the emptied cells back. A range that crosses a merge, a single cell, or a range outside the sheet is refused with a plain reason. The grid draws a merge as one cell over its range (the covered cells are not drawn; a merge whose top-left cell is scrolled out of view shows blank space). The sheet's `<mergeCells>` is written on export, also for sheets that had none. Unmerge was P3.
### P10 Row heights (contract 0.18.0): DONE, first version
The engine reads custom heights (`ht` with `customHeight`) from the file, sets and undoes them (`SheetMetaDelta.what = row_heights`) and writes them back (existing rows, rows that were not in the file, hidden rows keep `hidden`). `GET/PUT .../row-heights`; the grid draws rows at their height (points x 4/3 = pixels); dragging the border under a row number (double click: default again) saves the height for the selected rows, and a "Row height" panel in the Format area does the same from the keyboard. Left: automatic heights (wrapped text) are not computed; a file whose rows could not be indexed (rare) shows no custom heights; row insert/delete after setting a height asks to save first.
### P11 Read-only share link (contract 0.19.0): DONE, first version
The owner makes a link in the Share area (expiry never / 7 / 30 / 90 days, at most 20 live links per workbook); the address is shown once and only its SHA-256 is stored (`share_links`, migration 0012). `/s/<secret>` opens the workbook read only without signing in: name, sheets and cell values as the sheet shows them (no colours, merges, row heights, charts or other panels), nothing about the owner, file or workspace. Unknown, revoked and expired links answer the same 404; answers say no-store / no-referrer / noindex; 120 requests a minute per address (counted in the API process); the secret is kept out of the API and nginx logs (docs/SECURITY_MODEL.md). Left: formatting in the shared view, a view-only chart page, counting views, links for named people, rate limiting across several API processes.
### P12 Borders (contract 0.20.0): DONE, first version
The engine reads the file's borders (the four sides with line style and colour; diagonals are kept as the file has them but not modelled) and writes new ones: a format that changes a border gets a new `<border>` made from the old one with only the changed sides replaced. `FormatChange.borders` takes a preset (all, outline, inside lines, top, bottom, left, right, none) with a line style (thin, medium, thick, dashed, dotted, double, hair) and a colour, applied to the cells of the range side by side in ONE undoable step. The grid draws them as inset shadows (nothing moves); a "Borders" panel in the Format area. Left: dashed, dotted and double lines are drawn solid; an edge shared by two cells is set on both only for `all` and `inside`; diagonal borders; theme colours (shown as automatic).
### Still to do from P7
Number-range data validation that people can create; drawing a merge whose top-left cell is scrolled out of view; XLSX round-trip checks against files from real Excel for borders and row heights (the tests use hand-made files).

### P13 Owner's lists of 2026-12-10 and 2026-12-11: DONE, first version
First list (#139): Hijri conversion, dialogs on `<body>`, a new line in a cell, filter after rows or columns were inserted or deleted, value boxes in operation forms, leading zeros, tables from any selection. Second list (#140): drop-down arrow and whole-column lists, tick boxes, text boxes, print dialog and chart print, prices from links. Details: ROADMAP.md and REFERENCE.md. Left: items 21-23 of the ROADMAP (text boxes and price links in the `.xlsx`, scripted browser checks, contract types).

## P8. Pivot, automation, sharing
Status: the pivot form already existed as the `pivot` operation in the task panel (column pickers, live preview, apply, add to a tool), so the first slice is only a "Pivot table" button in the feature menu that opens the task panel on that form. Saved tools already run on any open file (Tools panel); the import card now offers "Open and run a saved tool" when the person has at least one (it opens the file on the Tools panel; nothing runs without their click). Still missing: the schedule. Share link not started.
- Pivot as a screen: choose rows/columns/values from the column list, live preview, refresh; builds on the `pivot` operation.
- Automation: saved tools can run on a new file, on import ("apply my cleaning tool"), and later on a schedule. VBA stays
  preserved and never executed.
- Read-only share link (not multi-user editing, which is planned separately).

## P9. A categorised interface
Done (web only, no contract change): the round "Features" menu is replaced by five area tabs under the search box (`features/workbook/AreaBar.tsx`, `areas.ts`): **Data** (clean/fix/join/split, data tables, filter, find, freeze, rows and columns), **Analyze** (charts, pivot table, group and total), **Format** (the format bar), **Review** (history and versions, explain cell, data health, import report), **Share** (save/export, saved tools). Pivot and group open the task search on that word. Each task keeps its name; one test guards that every task sits in exactly one area. The chosen area is remembered in the browser; arrow keys, Home and End move between tabs (reversed in right-to-left pages). The search box and the data-health badge stay on top. Left: the user test with 3-5 non-expert people (script in `UX_SPEC.md` section 12b), then move tasks between areas by what they say; P7/P8 features go into their area when they land (conditional formats and drop-down lists into Format, the pivot screen into Analyze, share link into Share).
With this many features the screen needs structure, not more buttons. Proposal to test with 3-5 non-expert users:
five areas: **Data** (clean, fix, join, split), **Analyze** (pivot, group, charts, suggestions), **Format** (cells, conditional
formats, validation), **Review** (history, versions, compare, errors), **Share** (export, links, tools). One search box and
the data-health badge stay on top; every task keeps its plain-language name and keywords. Build it after P1-P4 so there is
something real to organise, and measure with the test script in `UX_SPEC.md` section 12.

## Decisions taken in P1 (owner can change them)
Rules run when the person opens "Data health" (not on every selection); thresholds as in `SUGGESTIONS.md` (80%); suggestions
carry counts only, never cell values; dismissal is not stored yet (browser only, later); chart suggestions stay in the chart
builder for now.
