# Benchmarks: 100,000 rows x 20 columns

Status: **measured once, on one small machine; treat as order-of-magnitude evidence, not as a guarantee.** The performance budgets in `docs/TESTING_STRATEGY.md` are *targets to be validated*; this file is the validation attempt for the dataops package only (not the UI, not the real engine).

## How to reproduce
```
pip install -e ../../contracts/python -e '.[dev]'
python benchmarks/run.py --rows 100000 --sheet-rows 10000 --runs 5 [--only "sort"] [--out results.json]
```
`benchmarks/generate.py` creates the data: seeded (`20261113`), deterministic, 100,000 rows x 20 columns (3 int-like, 4 float-like, bool, 2 dates, 1 datetime, Persian names with Arabic-variant letters, ZWNJ, Persian digits with thousands separators, Jalali date text, comma-separated tags...), ~10% nulls, ~10% exact duplicate rows, plus a 10,001-row table for the join. Main table on disk: 4.8 MB (zstd Parquet).

Command used for the final numbers (in batches, because one long run was killed by the sandbox): `python benchmarks/run.py --rows 100000 --sheet-rows 10000 --runs 5 --only "<case>" [--mode table|sheet]`.

Method: every row below ran in a **fresh subprocess** (so peak RSS belongs to that case), through the **public executor and the real `ParquetTableStore`** (not internal functions). One warm-up call, then 5 timed calls; **median and worst** are reported. Each call gets a pristine copy of the input (a new table, or a restored in-memory grid), so destructive operations are always measured on the same data. "apply" includes reading the Parquet version, validation, planning, writing a new immutable version (or a new table) and updating the index. "preview" is `preview(op, ctx, limit=100)`, which computes the full plan and returns 100 rows.

## Environment (the only one measured)
| | |
|---|---|
| Commit | branch `feature branches` rebased on main `bf02d63` (contracts 0.3.0) |
| CPU / RAM | Intel Xeon @ 2.1 GHz, **1 core**, 4 GB (sandbox VM, not reference hardware) |
| Disk | local virtual disk (ext4) |
| Software | Python 3.12.3, polars 2.1.0 |

## Results: data tables (100,000 rows x 20 columns)
| Operation | preview s | apply median s | apply worst s | peak RSS MB |
|---|---:|---:|---:|---:|
| Parquet read + write of a new version (no operation) | - | 0.206 | 0.212 | 209 |
| sort (Persian text + number) | 0.142 | 0.434 | 0.505 | 210 |
| sort (binary text) | 0.112 | 0.310 | 0.399 | 210 |
| filter (and/or groups, text + number) | 0.054 | 0.070 | 0.071 | 210 |
| remove_duplicates (all columns) | 0.322 | 0.479 | 0.520 | 285 |
| remove_duplicates (2 columns, variant-insensitive) | 0.100 | 0.115 | 0.143 | 209 |
| change_type (Persian digits text -> int64) | 0.699 | 0.997 | 1.067 | 211 |
| find_replace (3 text columns, variant-insensitive) | 0.057 | 0.224 | 0.269 | 211 |
| fill (down, all columns) | 0.082 | 0.251 | 0.309 | 210 |
| clean_text (all text columns, all Persian options) | 0.560 | 0.791 | 0.870 | 211 |
| split_column (delimiter) | 0.122 | 0.313 | 0.323 | 211 |
| merge_columns (3 columns) | 0.127 | 0.314 | 0.363 | 210 |
| computed_column (arithmetic + if) | 0.049 | 0.249 | 0.302 | 210 |
| group_aggregate (10k keys, 4 aggregates) | 0.059 | 0.087 | 0.109 | 210 |
| group_aggregate (city, Persian-sorted groups) | 0.055 | 0.044 | 0.081 | 210 |
| pivot (10k keys x 8 columns) | 0.079 | 0.076 | 0.091 | 210 |
| unpivot (5 value columns -> 500k rows) | 0.054 | 0.201 | 0.234 | 210 |
| join (100k x 10k keys, left) | 0.061 | 0.284 | 0.389 | 210 |
| convert_calendar (to Jalali) | 0.102 | 0.279 | 0.402 | 210 |
| convert_calendar (from Jalali) | 0.093 | 0.324 | 0.418 | 210 |
| chart_data (sum by 8 categories) | - | 0.042 | 0.049 | 209 |
| **pipeline of 5 steps** (clean_text, remove_duplicates, change_type, sort, fill) | - | **3.813** | 4.314 | 331 |

(Preview can be larger than apply for cheap operations because the first few calls in a process include one-off costs that the warm-up only partly removes; read both columns as "about this long".)

## Results: sheet ranges, every operation (10,000 rows x 19 supported columns = 190,019 cells, in-memory test double)
Second, complete run (all 15 operations plus chart and pipeline). An earlier partial run measured some in-place cases 20-50% slower (for example sort 4.7 s against 3.1 s here): on this shared 1-core VM, **repeat-to-repeat variation is of that order**, so read these as "a few seconds", not as precise figures.

| Operation | preview s | apply median s | apply worst s | peak RSS MB |
|---|---:|---:|---:|---:|
| *in place on the range (one `write_range`, one delta)* | | | | |
| sort (Persian text + number) | 0.419 | 3.136 | 3.607 | 653 |
| sort (binary text) | 0.282 | 3.519 | 3.714 | 652 |
| remove_duplicates (all columns) | 0.308 | 3.073 | 3.369 | 635 |
| remove_duplicates (2 columns, variants) | 0.406 | 1.607 | 1.652 | 468 |
| change_type (Persian digits text -> int64) | 0.375 | 1.478 | 1.737 | 458 |
| find_replace (3 text columns, variants) | 0.424 | 1.134 | 1.351 | 446 |
| fill (down, all columns) | 0.286 | 1.399 | 1.454 | 478 |
| clean_text (all text columns, Persian options) | 0.436 | 1.761 | 1.892 | 482 |
| split_column (delimiter, grows by columns) | 0.767 | 3.703 | 4.851 | 500 |
| merge_columns (3 columns, grows by one column) | 0.891 | 5.283 | 5.756 | 550 |
| computed_column (arithmetic + if, grows by one column) | 0.431 | 3.531 | 3.559 | 466 |
| convert_calendar (to Jalali, replaces the column) | 0.311 | 1.646 | 1.709 | 460 |
| convert_calendar (from Jalali, replaces the column) | 0.451 | 1.426 | 1.651 | 460 |
| *creates a new table (nothing is written to the sheet)* | | | | |
| filter (and/or groups, text + number) | 0.269 | 0.279 | 0.413 | 355 |
| group_aggregate (10k keys, 4 aggregates) | 0.317 | 0.379 | 0.692 | 355 |
| group_aggregate (city, Persian-sorted groups) | 0.403 | 0.410 | 0.664 | 356 |
| pivot (10k keys x 8 columns) | 0.342 | 0.401 | 0.655 | 357 |
| unpivot (5 value columns) | 0.323 | 0.358 | 0.663 | 357 |
| join (with a 10k-key table, left) | 0.380 | 0.502 | 0.550 | 360 |
| chart_data (sum by 8 categories) | - | 0.315 | 0.581 | 354 |
| **pipeline of 5 steps** | - | **14.254** | 14.494 | 1081 |

**These sheet numbers do not include the real engine, and they are not at 100,000 rows. This is by design, not an omission:** contract decision CC-11 (ADR-013) caps one patch at **200,000 cells**, so an in-place operation on a sheet range can never touch more than about 10,000 rows x 20 columns. A 100,000 x 20 sheet is 2,000,000 cells; operations on it are refused with `too_large_for_history` (and the in-memory test double could not hold it in 4 GB anyway). The 100,000-row figures are therefore the data-table results above. Operations that create a new table read the range but write nothing back, which is why they are 5-10 times faster here than the in-place ones.

## Columnar sheet path (contracts 0.4.0): before and after
The row-major adapter (`list[list[Cell]]`) was the bottleneck of every sheet-range operation (about 7 microseconds per cell). Contract v0.4.0 added the optional `ColumnarExecContext`; the adapter now uses it when the range has no formulas, and writes only the body when the header row is unchanged. Both paths give identical results (see `tests/test_columnar_equivalence.py`: 15 operations, same final grid, same deltas, same undo, plus the entire suite re-run through the columnar double).

Command: `python benchmarks/sheet_paths.py [--only "<label>"] [--runs N]` (lean doubles, `benchmarks/doubles.py`) and `... --full-double` (the pydantic test double). 10,000 rows x 19 columns = 190,019 cells, same machine as above, median of 3-5 runs (worst in the PR description's raw output; variation between repeats on this VM is 10-40%).

**Lean doubles: the dataops side only, with a zero-cost engine.** "A": the row double hands out prebuilt `Cell` objects. "B": it builds a `Cell` per cell on read and parses rows on write, i.e. what any engine must do to honour `list[list[Cell]]`; the columnar double only slices and stores lists.

| Operation | A row s | A columnar s | gain | B row s | B columnar s | gain |
|---|---:|---:|---:|---:|---:|---:|
| sort (Persian text + number) | 1.39 | 0.11 | 12.9x | 3.73 | 0.12 | 32x |
| remove_duplicates (all columns) | 1.37 | 0.15 | 9.0x | 3.72 | 0.12 | 32x |
| change_type (Persian digits -> int64) | 1.33 | 0.19 | 6.9x | 3.53 | 0.16 | 23x |
| find_replace (3 text columns) | 1.35 | 0.13 | 10.9x | 4.03 | 0.10 | 40x |
| fill (down) | 3.05 | 0.23 | 13.1x | 5.56 | 0.11 | 50x |
| clean_text (Persian options) | 1.46 | 0.13 | 11.2x | 4.27 | 0.14 | 30x |
| convert_calendar (to Jalali, replace) | 1.31 | 0.09 | 14.2x | 3.57 | 0.09 | 41x |
| split_column (adds columns: header changes) | 1.56 | 0.99 | 1.6x | 3.78 | 1.09 | 3.5x |
| computed_column (adds a column: header changes) | 1.65 | 0.47 | 3.5x | 3.64 | 1.15 | 3.2x |

**The full test double (`tests/fakes.py`), which diffs every written cell with pydantic equality (like a naive engine):**

| Operation | row s | columnar s | gain |
|---|---:|---:|---:|
| sort | 3.60 | 3.49 | 1.0x |
| fill (down) | 1.44 | 1.53 | 0.9x |
| convert_calendar (to Jalali) | 1.27 | 1.84 | 0.7x |

What this means, honestly:
- Where the header is unchanged, the **dataops adapter cost fell by roughly an order of magnitude** (about 0.5 microseconds per cell instead of about 7). Where columns are added, the write stays on the exact path (the header row changes), so only the read gains: 1.6 to 3.5x.
- **Against the full test double there is no measurable benefit** (0.7x to 1.0x): its own per-cell diff and object building dominate, and its columnar methods convert back to cells to reuse it. The real benefit therefore **depends on the engine implementing the columnar methods natively** (no per-cell objects, no per-cell diff). That has not been measured: no real engine was available. The numbers above are the ceiling on what the dataops side can contribute, not a promise.
- The 200,000-cell patch cap still limits in-place sheet operations to about 10,000 x 20.

## Pipeline hand-off: planned frames kept in memory between steps
Before, every committed step re-read its input (a Parquet version or the sheet range) although phase 1 (the dry run) had just computed the same frame. Now the frames are kept (up to 512 MB, else it falls back) and committed directly; per-step deltas, undo and rollback are unchanged and tested identical (`tests/test_pipeline_handoff.py`: 10 sheet and 6 table pipelines, with and without hand-off, both sheet paths; mutation-checked).

5-step pipeline (clean_text, remove_duplicates, change_type, sort, fill), median of 3, seconds:

| Target | hand-off off | hand-off on | gain |
|---|---:|---:|---:|
| data table, 100,000 x 20 (real `ParquetTableStore`) | 2.56 | 1.43 | 1.8x |
| sheet, 10,000 x 19, row path, full test double | 12.70 | 12.63 | 1.0x |
| sheet, 10,000 x 19, columnar path, full test double | 14.85 | 12.37 | 1.2x |

Reading: on tables it removes the Parquet re-reads and is worth about 1.8x (what remains is writing one version per step, which the per-step undo requires). On sheets the full test double's own per-cell diff dominates (about 2.5 s per step), so nothing measurable changes; with a real engine the saving is one `read_range` per step, which has not been measured. Peak memory on the table pipeline: 297 MB with hand-off, 331 MB without (the held frames are offset by not re-reading).

## Where the sheet time went before the columnar path (profile of `sort`, same 10,000 rows)
| Step | seconds |
|---|---:|
| Polars plan (the actual sort) | 0.012 |
| `read_range` of the test double | 0.16 |
| adapter: cells -> typed columns | ~0.55 |
| adapter: columns -> cell values | ~0.80 |
| `write_range` of the test double (diff of 190k cells with pydantic equality) | ~4.2 |

So the dataops adapter costs about **7 microseconds per cell** (~1.35 s for 190k cells); the rest is the test double and says nothing about the real engine. Extrapolating the adapter alone to 2,000,000 cells gives roughly 14 s (an extrapolation, not a measurement). The Polars part is negligible.

## Reading against the stated budget
- "Sort/filter/dedupe at 100k rows: interactive (seconds)": **met on data tables** on this machine (apply 0.07 to 0.5 s; preview 0.05 to 0.3 s). On sheet ranges (at most ~190k cells because of the patch cap) in-place operations take about 1 to 5 s with the test double; most of that is cell-by-cell conversion and the double's own `write_range`, and the real engine's cost is unmeasured, so "interactive on sheets" is **not demonstrated**.
- Memory: about 210 MB per 100k x 20 table operation (285 MB for full-row dedupe, 331 MB for the 5-step pipeline).
- The 5-step table pipeline takes 3.8 s because every step re-reads and re-writes a Parquet version (this is the "no in-memory hand-off between committed steps" limitation in the README); 0.2 s of that per step is the Parquet round trip measured in the first row.

## Findings and suggested follow-ups (not done)
1. ~~A columnar path for sheet ranges~~ **done** (contract v0.4.0 + the adapter; see the section above). It still needs an engine that implements it natively to pay off.
2. In-memory hand-off between pipeline steps (keep the frame, write one version per step at the end) would cut the pipeline time roughly in half but needs care to keep per-step deltas and rollback exact.
3. Measure on reference hardware with more than one core before quoting any number outside this repository.

## Known limits of this measurement
Single machine, single core, small RAM; synthetic data (Persian-heavy text, 10% nulls, 10% duplicates); 5 runs per case; times can vary by a few tens of percent between runs (compare the worst column); the join benchmark uses ~10 matches per key; larger-than-memory data was not tested.


## Large data: 1,000,000 and 3,000,000 rows (`benchmarks/big.py`)

Same status as above: **measured on one small machine (1 core, 4 GB, polars 2.x), one timed call per case; expect ±30% noise.** Data is generated vectorised from a hash of the row number (7 columns: id, 7-digit text key with N/10 distinct values, city, month, amount, qty with 10% nulls, a name with Arabic-variant letters); joins use a lookup table of N/10 rows; `compare_tables` uses a second version with 1% of the amounts changed, 0.5% of the rows removed and 0.5% new. Every case runs in a fresh subprocess through the public executor and the real `ParquetTableStore`; "apply" includes reading the input, planning and writing the result. "+MB" is the growth of the process peak over its state after loading the three input tables (that is what the operation itself needs).

| Operation | 1M s | 1M +MB | 3M s | 3M +MB |
|---|---:|---:|---:|---:|
| join (N x N/10 keys, left) | 0.75 | 94 | 2.7 | 119 |
| join (inner, trim + case + Persian variants on the text key) | 1.31 | 92 | 4.7 | 195 |
| group_aggregate (12 groups, 3 aggregates) | 0.10 | 0 | 0.26 | 0 |
| group_aggregate (N/10 keys, 3 aggregates) | 0.30 | 24 | 0.86 | 40 |
| group_aggregate (N/10 keys, variants, sorted) | 0.60 | 51 | 1.64 | 114 |
| pivot (12 x 12) | 0.27 | 0 | 0.99 | 0 |
| pivot (N/10 keys x 12 months) | 0.68 | 4 | 2.62 | 0 |
| unpivot (3 value columns, 3M -> 9M rows) | 0.50 | 57 | 1.99 | 105 |
| map_values (N values, N/10 mapping) | 0.60 | 85 | 1.81 | 199 |
| compare_tables (N vs N, 1% changed) | 1.20 | 324 | 4.08 | 798 |
| remove_duplicates (key, keep max amount) | 0.40 | 41 | 1.40 | 83 |
| remove_duplicates (key, most_filled) | 0.48 | 34 | 1.35 | 89 |
| remove_duplicates (key, first) | 0.35 | 55 | 1.00 | 147 |
| sort (text + number) | 1.49 | 137 | 4.44 | 404 |
| clean_text (Persian options, 1 column) | 0.58 | 0 | 1.84 | 0 |
| 4-step pipeline (clean_text, dedupe keep max, computed_column, sort), in-memory hand-off | - | - | 3.4 | 0 |
| the same pipeline without the hand-off (re-reads each step) | - | - | 6.5 | 0 |

**Reading it:** everything scales linearly (3x the rows = 2.5-3.5x the time), nothing is quadratic, and the memory an operation adds is a small multiple of one table (the input itself is ~140 MB per million rows here). The in-memory hand-off between pipeline steps halves the pipeline time and adds no memory.

**What this run found and changed (both with the numbers before / after, 1M rows):**
- `compare_tables` first held four copies of every compared column and sorted the whole joined table before dropping unchanged rows: **+880 MB, 1.25 s -> +324 MB, 1.2 s** (one lazy streaming plan; the unchanged rows are dropped before the sort). At 3M rows the first version would have needed ~2.6 GB on top of the inputs.
- `remove_duplicates` with a keep rule sorted the whole table: **+165 MB -> +41 MB** (it now ranks a narrow table of keys and the compared value, then keeps the winners with a semi-join, in the original order).
- `unpivot` had no size guard: rows x value columns is now capped at 50,000,000 (`result_too_large`, `/params/value_columns`), before anything is computed. `join` (5,000,000 matched pairs, counted before it materialises) and `pivot` (200 columns) already had such guards; the new tests pin all three.

**Not measured:** the HTTP/API layer, the real engine's sheet ranges (a sheet range is capped by cell count, not by this), and anything above 3M rows on this machine (the 4 GB limit is the reason).
