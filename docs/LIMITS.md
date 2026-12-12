# Limits and measured performance

Numbers below were measured by `apps/web/e2e/perf_real.py` on the real stack (real engine, PostgreSQL 16, one uvicorn worker, Chromium),
on a 2-vCPU / 8 GB sandbox, API called directly (no nginx). Data from `apps/web/e2e/perf_gen.py`: 100,000 rows x 10 columns
(CSV 11.8 MB, XLSX 9.8 MB) and a formulas workbook (4.0 MB: `F=SUM(A:E)`, `G=F*2` per row plus one `SUM` over all 100,000 rows).
Treat them as an order of magnitude, not a promise: re-run the script on your hardware.

| Measurement (100,000 rows) | CSV | XLSX | XLSX with 200,000 formulas |
|---|---|---|---|
| Upload + import job | 2.4–3.7 s | 1.0–1.1 s (lazy parse) | 12.7 s (includes one full recalculation) |
| First 100x26 window | < 0.5 s | ~20 ms | ~15 ms |
| Window at the last rows | ~20 ms | ~40 ms | ~17 ms |
| Edit one cell | 12–21 ms | 14–16 ms | 67–139 ms (recalculates dependents, incl. the 100,000-row SUM) |
| Edit 10,000 cells in one request / undo it | 0.5 s / 0.4 s | | undo of one edit: 13 ms |
| Clear 50,000 cells (the per-request maximum) | 2.5 s | | |
| API memory after import (RSS) | ~765 MB | ~885 MB | ~1.2 GB |

Browser (Chromium, formulas workbook): open to first cells 0.4 s; Ctrl+End to row 100,000 0.2 s; type + Enter until the screen shows the
value 0.1 s; 60 x PageDown 2.6 s; about 480 cells in the DOM at any time (virtual scrolling).

## Hard limits (enforced)
- Upload: 100 MiB per file (nginx streams it; the API checks again).
- One edit/paste/clear request: at most 50,000 cells = one undo step. Larger selections are refused with a message.
- Paste beyond Excel's grid (1,048,576 rows, 16,384 columns) is dropped.
- A single API worker: requests of one process are served one by one, and imports/recalculation hold the engine.

## Known limits (not enforced, be aware)
- Memory is the real ceiling: roughly 8–12 KB of RAM per formula cell, 7–9 KB per data cell in the open workbook. 100,000 x 10 plus formulas needs about 1.2 GB of API memory; several large workbooks open at once add up.
- The first full recalculation of a large imported file happens inside the import job (13 s for 200,000 formulas).
- Paste does not shift relative references in formulas; dates pasted from text stay text (giving the cells a date number format converts date-like text); no optimistic display (the screen shows what the server computed, after the round trip).
- Docker images were not built in the sandbox (see `deploy/README.md`), so numbers behind nginx and in containers are unmeasured.
- Formula coverage gaps are listed in `docs/ROADMAP.md`.

### Cell formatting
- One format request changes at most 50,000 cells (whole-column formatting is not supported yet).
- Fonts, fills and colours that Excel stores as theme or indexed colours are shown without colour; formatting them sets an explicit RGB colour.
- Borders (preset, line style, colour) and row heights can be changed and are drawn; merges are drawn and can be made and unmerged; wrapped text is clipped to the row height, and a cell with several lines (typed with the down arrow or Alt+Enter) is shown on one line. Column widths can be changed by dragging. Colour rules (greater/less/between/equal, contains text, duplicate, unique) can be made and are drawn; blank cells are never coloured (Excel colours them for "less than"), and colour scales, data bars and formula rules are kept from files but not drawn or editable; data validation can be made as a drop-down list (other kinds are kept as the file has them).
- Formats made in Gridora are appended to the file's `styles.xml`; existing entries never change. Workbooks whose `styles.xml` uses prefixed XML namespaces cannot be formatted.
- Number formats show server-made text (`Cell.d`); dates keep using the grid's own date display (calendar preference).

### Special cells, text boxes, print and prices (2026-12)
- Drop-down list: at most 255 characters per item and 200 items, no quotes or commas inside an item (commas separate items when typing). Tick boxes are two such items.
- Text boxes: at most 100 per sheet, 2,000 characters each, saved about half a second after the last change; they are not in the cell history and not in the downloaded `.xlsx`.
- Print: at most 5,000 rows by 60 columns per print (select a smaller range to print more in parts); columns are sized from their text (56 to 320 px); the page setup stored inside an Excel file is not read; a 3D chart may print blank.
- Prices from links: a page is read for at most 10 seconds and 2 MB, with at most 3 redirects; a refresh updates at most 60 links (six at a time); only public `http`/`https` addresses on ports 80/443; pages that build the price with JavaScript or refuse automated requests give "no price found". The links are kept in the database with the workbook, not in the `.xlsx`.
