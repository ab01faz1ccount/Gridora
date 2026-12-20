// "Format as table": which ranges get which look, as plain data (so it is tested without the grid).
import type { FormatChange, FormatPart, Range } from "@contracts";

export interface Palette { id: string; header: string; band: string }
export const PALETTES: readonly Palette[] = [
  { id: "blue", header: "#1F4E79", band: "#DEEAF6" },
  { id: "green", header: "#2E7D32", band: "#E3F1E4" },
  { id: "red", header: "#B71C1C", band: "#F8E0E0" },
  { id: "gray", header: "#455A64", band: "#E8ECEE" },
  { id: "purple", header: "#6A1B9A", band: "#EEE3F4" },
  { id: "orange", header: "#E65100", band: "#FCE8DA" },
];

export type TotalFn = "none" | "sum" | "average" | "count" | "min" | "max";
/** SUBTOTAL codes that skip rows hidden by a filter (the 100s): the total follows the filter, as Excel's total row does. */
export const SUBTOTAL: Record<Exclude<TotalFn, "none">, number> = { average: 101, count: 103, max: 104, min: 105, sum: 109 };
export const MAX_BANDS = 480; // the server takes at most 500 extra ranges
export const HEADER_FONT = "#FFFFFF";

export interface TableBox { r0: number; c0: number; r1: number; c1: number }

/** The formula of one column of the total row; `from`/`to` are 1-based row numbers of the data. */
export const totalFormula = (fn: Exclude<TotalFn, "none">, col: string, from: number, to: number) =>
  `=SUBTOTAL(${SUBTOTAL[fn]},${col}${from}:${col}${to})`;

export interface StylePlan { range: Range; change: FormatChange; extra: FormatPart[]; bandsCut: boolean }

/**
 * `box` is the table with its header row on top; `total` adds a row after it that is formatted too (the
 * formulas are written separately). Banded rows: every second data row, starting with the second one.
 */
export function planStyle(sheetId: string, box: TableBox, p: Palette, banded: boolean, total: boolean): StylePlan {
  const rg = (r0: number, r1: number): Range => ({ sheet_id: sheetId, r0, c0: box.c0, r1, c1: box.c1 });
  const extra: FormatPart[] = [];
  let cut = false;
  if (banded) {
    for (let r = box.r0 + 2; r <= box.r1; r += 2) {
      if (extra.length >= MAX_BANDS) { cut = true; break; }
      extra.push({ range: rg(r, r), change: { fill_color: p.band } });
    }
  }
  if (total) {
    extra.push({ range: rg(box.r1 + 1, box.r1 + 1), change: { bold: true, borders: { preset: "top", style: "thin", color: p.header } } });
  }
  return { range: rg(box.r0, box.r0), change: { bold: true, fill_color: p.header, font_color: HEADER_FONT }, extra, bandsCut: cut };
}
