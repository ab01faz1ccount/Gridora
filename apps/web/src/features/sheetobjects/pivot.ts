// What an Excel pivot table of the file says, and the parameters of our own pivot operation that rebuild it.
import type { ExcelPivot } from "@contracts";
import type { OpSeed } from "@/state/ui";

const FN: Record<string, "sum" | "avg" | "count" | "min" | "max"> = {
  sum: "sum", average: "avg", count: "count", countNums: "count", min: "min", max: "max",
};

/** "A1:C4" to cell numbers (zero based); null when it is not a plain range. */
export function parseSpan(ref: string): { r0: number; c0: number; r1: number; c1: number } | null {
  const m = /^\$?([A-Za-z]{1,3})\$?(\d+)(?::\$?([A-Za-z]{1,3})\$?(\d+))?$/.exec(ref.trim());
  if (!m) return null;
  const col = (s: string) => [...s.toUpperCase()].reduce((n, ch) => n * 26 + ch.charCodeAt(0) - 64, 0) - 1;
  const r0 = Number(m[2]) - 1, c0 = col(m[1] ?? "A");
  const r1 = m[4] ? Number(m[4]) - 1 : r0, c1 = m[3] ? col(m[3]) : c0;
  return { r0: Math.min(r0, r1), c0: Math.min(c0, c1), r1: Math.max(r0, r1), c1: Math.max(c0, c1) };
}

export type Rebuild =
  | { ok: true; seed: OpSeed; notes: ("manyColumns" | "manyValues" | "otherFunction" | "filters")[] }
  | { ok: false; why: "otherSheet" | "noSource" | "noColumns" | "noRows" | "noValues" };

/** The pivot operation (rows, one column field, one value) that rebuilds the file's pivot table from its source cells. */
export function rebuild(p: ExcelPivot, currentSheetName: string): Rebuild {
  const span = p.source_ref ? parseSpan(p.source_ref) : null;
  if (!p.source_sheet || !span || p.source_name) return { ok: false, why: "noSource" };
  if (p.source_sheet.toLowerCase() !== currentSheetName.toLowerCase()) return { ok: false, why: "otherSheet" };
  const value = p.values[0];
  if (p.rows.length === 0) return { ok: false, why: "noRows" };
  if (p.cols.length === 0) return { ok: false, why: "noColumns" };
  if (!value) return { ok: false, why: "noValues" };
  const notes: Extract<Rebuild, { ok: true }>["notes"] = [];
  if (p.cols.length > 1) notes.push("manyColumns");
  if (p.values.length > 1) notes.push("manyValues");
  if (!(value.func in FN)) notes.push("otherFunction");
  if (p.filters.length > 0) notes.push("filters");
  return { ok: true, notes, seed: { type: "pivot", range: span,
    params: { has_header: true, index: p.rows, columns: p.cols[0], values: value.field, fn: FN[value.func] ?? "sum" } } };
}
