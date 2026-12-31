# Gridora

A self-hosted, browser-based spreadsheet and data platform for people who want the power of Excel without its complexity. It runs entirely inside your own network: no AI features and no external services. The one thing the server fetches from outside is a product page you ask it to read for a price (see below); nothing else leaves the server.

The interface is Persian-first and right-to-left, with Jalali calendar support, Persian and Arabic-Indic digits, and Persian-aware sorting in the data tools and text cleaning. English works too.

## What you can do

- **Open and edit workbooks.** Upload `.xlsx`, `.xlsm` or `.csv` (up to 100 MB). A virtualized grid keeps 100,000+ rows fast; edits are saved as you go, with unlimited undo and redo and a readable history.
- **Use formulas.** 456 functions (maths, statistics and distributions, finance, text, dates, lookup, engineering), dynamic arrays (`FILTER`, `SORT`, `UNIQUE`, `SEQUENCE` and friends that spill into neighbouring cells), `LET`/`LAMBDA`, Excel number formats including custom codes, and a calendar mode (Jalali by default, Gregorian or Hijri on request, with Jalali/Hijri date functions).
- **Check data health.** One panel looks at the table and says what could be tidied (duplicates, extra spaces, Arabic letters, mixed digits, numbers or dates stored as text, Jalali dates, blank cells to fill, columns to split) and opens the matching task with its settings filled in. Rule based, nothing changes until you apply it.
- **Work like in a spreadsheet.** Find (Ctrl+F), header filters with value lists (also after rows or columns were inserted or deleted), freeze panes, insert and delete rows and columns, drag to resize columns and rows, fill handle and Ctrl+D/R, Ctrl multi-selection, bold/italic/underline/strikethrough, font, size, colours, borders, alignment, wrap and number format, merge and unmerge cells, colour rules (conditional formatting), new empty file, named versions with a cell's change log. A new line inside a cell: the down arrow (or Alt+Enter) while editing. Typing `007` keeps the leading zeros (Excel's General format would drop them).
- **Special cells.** Make a column, row or selection a **drop-down list** (an arrow in the cell; pick instead of typing; whole columns also cover rows added later) or a **tick box** with your own two texts (for example "done" / "not done"): in the app it is a tick, in the downloaded Excel file the matching text is written.
- **Text boxes.** Free text laid over the sheet where there is no cell: drag, resize, size, bold, colour. Kept with the workbook (not written into the `.xlsx`).
- **Print.** A print dialog with paper size, automatic or chosen direction, fit to paper width or to one page, margins, repeated header row, grid lines and row/column headings, so a sheet is not cut off or crooked on paper; the full-screen chart page prints the chart alone.
- **Prices from links.** Type a product page address in a cell and the price (in rial; toman is converted) takes its place; editing the cell shows the address again; "Update prices" refreshes every link of the sheet. Only public web addresses are read (never the server's own network); the page is read by the server, so this is the one feature that connects out.
- **Understand and review.** "Why this error?" and "Explain cell", a formula check for silent mistakes, the cause of unmatched join rows, and a read-only share link for a workbook.
- **Clean and analyse data with buttons, not formulas.** Sort, filter, remove duplicates, find and replace, fill, clean text (including Persian/Arabic letter and digit normalisation), split and merge columns, change types, computed columns, group and total, pivot, unpivot, join, calendar conversion (Gregorian, Jalali and Hijri in any direction). Every operation shows a preview and what it will change before you apply it, and can be undone.
- **Work with Data Tables.** Large, tidy tables stored as versioned Parquet, kept separate from sheets but connected to them. Every change is a new version you can go back to.
- **Make charts** with a guided builder and live preview: bar (vertical, horizontal, stacked, 100 %), line, area, pie and donut, scatter, histogram, box plot, heatmap, treemap and waterfall, from a selected range or a Data Table, with filters, sorting, Top N, date grouping (Jalali, Gregorian, Hijri), statistical column types, a 3D view of bars and pies, a chart design system with per-type settings, and a full-screen chart page that can print.
- **Reuse your work.** Do a task, choose "Add to a new tool", repeat for the next steps and save: the tool asks only for the values you marked, and runs again on other data.
- **Export** to `.xlsx` or `.csv`, with a report of anything that could not be carried over.

Every capability above is available through the HTTP API and has a screen in the web interface. The interface is organised in five areas (Data, Analyze, Format, Review, Share) under a task search box. What is still missing (drag-and-drop pivot, real-time collaboration, text boxes and price links inside the `.xlsx`, and more) is listed in the [roadmap](docs/ROADMAP.md).

## Excel compatibility

Gridora reads and writes standard Excel files and keeps what it does not understand (pivot tables, charts, macros, conditional formats and more) byte for byte instead of dropping it. Every import and export produces a compatibility report listing what was preserved, what is editable and what is not. Gridora does not claim full Excel compatibility; the tested behaviour is what [the compatibility strategy](docs/COMPATIBILITY_STRATEGY.md), the report and the [test corpus](corpus/README.md) show. VBA is preserved and never run.

## Install

You need Docker with Compose.

```bash
cd deploy
cp .env.example .env            # set POSTGRES_PASSWORD (letters and digits) and the first admin
./scripts/make-dev-cert.sh      # self-signed certificate for a trial; see deploy/TLS.md for real ones
docker compose up -d --build
docker compose ps               # wait until api, nginx and postgres are healthy
```

Open `https://localhost`, sign in with the admin from `.env`, then remove the bootstrap variables from `.env` and run `docker compose up -d` again. More users: `docker compose exec api python -m gridora_api.cli create-user --username NAME --password-stdin`. Backups, restore, upgrades and logs: [deploy/RUNBOOK.md](deploy/RUNBOOK.md).

## How it is built

One FastAPI process imports two Python packages through typed interfaces; a React + TypeScript app talks to it over REST; PostgreSQL holds accounts, metadata and history; files and Data Table versions live on disk. Nginx terminates TLS.

| Part | Folder | Role |
|---|---|---|
| Workbook engine | [packages/engine](packages/engine) | Cell model, XLSX/CSV import and export, formulas, edits and undo deltas, compatibility report |
| Data operations | [packages/dataops](packages/dataops) | Operations, pipelines, tools, Data Tables, chart data, Persian text and calendar handling |
| API | [apps/api](apps/api) | Accounts, workspaces, jobs, history, composition of the two packages |
| Web app | [apps/web](apps/web) | Persian-first RTL interface |
| Contracts | [contracts](contracts) | The shared types and interfaces every module obeys |
| Deployment | [deploy](deploy) | Docker Compose: nginx, api, postgres, backup |
| Test corpus | [corpus](corpus) | Real-world and hostile workbooks with a manifest |

Uploads are treated as hostile: files are validated before parsing, parsed with size, ratio and depth limits, never extracted to disk and never executed.

## Documentation

- [Project reference](docs/REFERENCE.md) — what every module does, in detail
- [Roadmap](docs/ROADMAP.md) — status and what remains
- [Architecture](docs/ARCHITECTURE.md) · [Data model](docs/DATA_MODEL.md) · [API contracts](docs/API_CONTRACTS.md) · [Module boundaries](docs/MODULE_BOUNDARIES.md)
- [Compatibility](docs/COMPATIBILITY_STRATEGY.md) · [Security](docs/SECURITY_MODEL.md) · [Limits and measured performance](docs/LIMITS.md)
- [UX specification](docs/UX_SPEC.md) · [Persian/RTL specification](docs/I18N_SPEC.md) · [Operations catalog](docs/OPERATIONS_CATALOG.md)
- [Plan for common Excel problems](docs/PROBLEMS_PLAN.md) · [Decisions](docs/DECISIONS.md) · [Testing](docs/TESTING_STRATEGY.md) · [Contributing](docs/CONTRIBUTING.md) · [Third-party notices](THIRD_PARTY_NOTICES.md)
