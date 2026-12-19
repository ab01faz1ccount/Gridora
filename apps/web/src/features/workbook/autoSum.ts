// "Auto function": a ready-made live formula under (or beside) the numbers, so nobody has to type one.
// Select the numbers and pick Sum: the result goes under them. Select the empty cell under a column and it
// sums the numbers right above it. The result is a real formula, so it follows later changes.
import { columnLetters } from "@/grid/geometry";
import type { RangeBounds } from "@/grid/selection";

export const AUTO_FUNCTIONS = ["SUM", "AVERAGE", "COUNT", "MAX", "MIN"] as const;
export type AutoFunction = (typeof AUTO_FUNCTIONS)[number];

export interface AutoEdit {
  r: number;
  c: number;
  text: string;
}

/** `raw` is the cell as typed ("" when empty); a formula counts as a number. */
type Raw = (r: number, c: number) => string;

const isNum = (raw: string): boolean => {
  const s = raw.trim();
  return s.startsWith("=") || (s !== "" && Number.isFinite(Number(s.replace(/[,٬]/g, ""))));
};

const ref = (r: number, c: number): string => `${columnLetters(c)}${r + 1}`;
const formula = (fn: AutoFunction, r0: number, r1: number, c: number): string =>
  `=${fn}(${r0 === r1 ? ref(r0, c) : `${ref(r0, c)}:${ref(r1, c)}`})`;

/** The formulas to write for the selection, or [] when there is nothing to total. */
export function autoFormulas(b: RangeBounds, fn: AutoFunction, raw: Raw, rowCount: number): AutoEdit[] {
  const single = b.r0 === b.r1 && b.c0 === b.c1;
  if (single) {
    // the empty cell under a column of numbers: total the run of numbers right above it
    let top = b.r0;
    while (top > 0 && isNum(raw(top - 1, b.c0))) top--;
    if (top < b.r0) return [{ r: b.r0, c: b.c0, text: formula(fn, top, b.r0 - 1, b.c0) }];
    // otherwise the run of numbers to its left, in the same row
    let left = b.c0;
    while (left > 0 && isNum(raw(b.r0, left - 1))) left--;
    if (left < b.c0) return [{ r: b.r0, c: b.c0, text: `=${fn}(${ref(b.r0, left)}:${ref(b.r0, b.c0 - 1)})` }];
    return [];
  }
  const out: AutoEdit[] = [];
  const target = b.r1 + 1;
  if (target >= rowCount + 1000) return [];
  for (let c = b.c0; c <= b.c1; c++) {
    let any = false;
    for (let r = b.r0; r <= b.r1 && !any; r++) any = isNum(raw(r, c));
    if (any) out.push({ r: target, c, text: formula(fn, b.r0, b.r1, c) });
  }
  return out;
}

/** The first result cell that is outside the selection and already holds something (it would be overwritten). */
export function occupiedTarget(edits: AutoEdit[], b: RangeBounds, raw: Raw): AutoEdit | undefined {
  return edits.find((e) => (e.r < b.r0 || e.r > b.r1 || e.c < b.c0 || e.c > b.c1) && raw(e.r, e.c) !== "");
}
