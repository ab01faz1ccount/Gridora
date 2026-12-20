// The drawing of a sparkline as numbers: pure functions, so they are tested without a browser.
import type { SparkKind } from "./sparkApi";

export interface Mark { x: number; y: number; w: number; h: number; neg?: boolean }
export interface Drawing { path: string | null; marks: Mark[]; dot: { x: number; y: number } | null }

const PAD = 3;

/** `values`: numbers, or null for an empty/text cell. Draws into a w x h box; `rtl` runs the series right to left. */
export function draw(kind: SparkKind, values: (number | null)[], w: number, h: number, rtl: boolean): Drawing {
  const n = values.length;
  const nums = values.filter((v): v is number => v !== null && Number.isFinite(v));
  const none: Drawing = { path: null, marks: [], dot: null };
  if (n === 0 || nums.length === 0 || w <= 2 * PAD || h <= 2 * PAD) return none;
  const lo = Math.min(...nums), hi = Math.max(...nums);
  const iw = w - 2 * PAD, ih = h - 2 * PAD;
  const xAt = (i: number) => PAD + (n === 1 ? iw / 2 : (iw * (rtl ? n - 1 - i : i)) / (n - 1));
  if (kind === "line") {
    const yAt = (v: number) => PAD + (hi === lo ? ih / 2 : ih * (1 - (v - lo) / (hi - lo)));
    let d = "", pen = false, dot: { x: number; y: number } | null = null;
    values.forEach((v, i) => {
      if (v === null || !Number.isFinite(v)) { pen = false; return; } // a gap where there is no number
      const x = xAt(i), y = yAt(v);
      d += `${pen ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`;
      pen = true;
      dot = { x, y }; // the last number in the series
    });
    return { path: d, marks: [], dot };
  }
  const slot = iw / n, bar = Math.max(1, slot * 0.7);
  const marks: Mark[] = [];
  if (kind === "column") {
    const base = Math.min(0, lo), top = Math.max(0, hi), span = top - base || 1;
    const zeroY = PAD + ih * (top / span);
    values.forEach((v, i) => {
      if (v === null || !Number.isFinite(v)) return;
      const hh = Math.max(1, (ih * Math.abs(v)) / span);
      const x = PAD + slot * (rtl ? n - 1 - i : i) + (slot - bar) / 2;
      marks.push({ x, y: v >= 0 ? zeroY - hh : zeroY, w: bar, h: hh, neg: v < 0 });
    });
  } else {
    const mid = PAD + ih / 2, hh = ih / 2 - 1;
    values.forEach((v, i) => {
      if (v === null || !Number.isFinite(v) || v === 0) return;
      const x = PAD + slot * (rtl ? n - 1 - i : i) + (slot - bar) / 2;
      marks.push({ x, y: v > 0 ? mid - hh : mid + 1, w: bar, h: hh, neg: v < 0 });
    });
  }
  return { path: null, marks, dot: null };
}
