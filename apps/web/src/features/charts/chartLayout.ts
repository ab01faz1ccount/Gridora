// The arithmetic of drawing a chart (no DOM): stacking, axis ranges, tick marks, label picking, pie slices.
// Pure functions so they can be tested without a browser. ChartView only turns their results into SVG.
import type { ChartSpec } from "@contracts";

export type StackMode = "none" | "stacked" | "percent";
export type Values = (number | null)[];

/** Stacking only makes sense for bars and areas; `stack` wins over the old `stacked` flag. */
export function stackMode(spec: ChartSpec): StackMode {
  if (spec.type !== "bar" && spec.type !== "area") return "none";
  return spec.options.stack ?? (spec.options.stacked ? "stacked" : "none");
}

/** One drawn value: `v` is the real number, [lo, hi] is the interval it covers on the value axis. */
export interface Seg { v: number; lo: number; hi: number }

/**
 * Intervals for every series and category. Empty values stay empty (no segment), they are never turned into 0.
 * Stacked: positives pile up above zero and negatives below it, so mixed signs never overlap.
 * Percent: each category is scaled so its absolute values add up to 100.
 */
export function buildSegments(values: Values[], mode: StackMode): (Seg | null)[][] {
  const n = Math.max(0, ...values.map((s) => s.length));
  const out: (Seg | null)[][] = values.map(() => Array.from({ length: n }, () => null));
  for (let i = 0; i < n; i++) {
    let pos = 0;
    let neg = 0;
    const denom = mode === "percent" ? values.reduce((a, s) => a + Math.abs(s[i] ?? 0), 0) : 1;
    values.forEach((s, k) => {
      const v = s[i];
      if (v === null || v === undefined) return;
      if (mode === "none") {
        out[k]![i] = { v, lo: Math.min(0, v), hi: Math.max(0, v) };
        return;
      }
      const d = mode === "percent" ? (denom ? (v / denom) * 100 : 0) : v;
      if (d >= 0) { out[k]![i] = { v, lo: pos, hi: pos + d }; pos += d; }
      else { out[k]![i] = { v, lo: neg + d, hi: neg }; neg += d; }
    });
  }
  return out;
}

export interface Ticks { ticks: number[]; lo: number; hi: number }

const clean = (v: number): number => Number(v.toPrecision(12));

/** Round tick marks (1, 2, 5 x 10^k) that cover [lo, hi]; the returned range is widened to the first/last tick. */
export function niceTicks(lo: number, hi: number, count = 5): Ticks {
  if (!Number.isFinite(lo) || !Number.isFinite(hi)) return { ticks: [0, 1], lo: 0, hi: 1 };
  if (lo > hi) [lo, hi] = [hi, lo];
  if (lo === hi) {
    const pad = lo === 0 ? 1 : Math.abs(lo) * 0.1;
    lo -= pad;
    hi += pad;
  }
  const rough = (hi - lo) / Math.max(1, count - 1);
  const mag = 10 ** Math.floor(Math.log10(rough));
  const f = rough / mag;
  const step = (f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10) * mag;
  const first = Math.floor(lo / step + 1e-9) * step;
  const last = Math.ceil(hi / step - 1e-9) * step;
  const ticks: number[] = [];
  for (let v = first; v <= last + step / 2; v += step) ticks.push(clean(v));
  return { ticks, lo: ticks[0]!, hi: ticks[ticks.length - 1]! };
}

/** Value-axis range of the drawn segments. Bars and areas always include zero; lines and points need not. */
export function valueRange(segs: (Seg | null)[][], mode: StackMode, includeZero: boolean): { lo: number; hi: number } {
  let lo = Infinity;
  let hi = -Infinity;
  for (const row of segs) for (const s of row) if (s) { lo = Math.min(lo, s.lo, s.hi); hi = Math.max(hi, s.lo, s.hi); }
  if (!Number.isFinite(lo)) return { lo: 0, hi: 1 };
  if (includeZero || mode !== "none") { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
  if (mode === "percent") { lo = Math.min(lo, 0); hi = Math.max(hi, 100); }
  return { lo, hi };
}

/** Indexes of the category labels to show so they do not overlap (always the first one, evenly spaced). */
export function pickLabelIndexes(count: number, max: number): number[] {
  if (count <= 0) return [];
  const step = Math.max(1, Math.ceil(count / Math.max(1, max)));
  const out: number[] = [];
  for (let i = 0; i < count; i += step) out.push(i);
  return out;
}

export function shorten(text: string, max: number): string {
  const chars = [...text];
  return chars.length <= max ? text : `${chars.slice(0, Math.max(1, max - 1)).join("")}…`;
}

/** Compact axis number: 1500 -> 1.5k, 2,300,000 -> 2.3M; small numbers keep two decimals at most. */
export function compact(v: number): string {
  const a = Math.abs(v);
  if (a >= 1e9) return `${clean(v / 1e9)}B`;
  if (a >= 1e6) return `${clean(Math.round(v / 1e5) / 10)}M`;
  if (a >= 1e3) return `${clean(Math.round(v / 100) / 10)}k`;
  return String(clean(Math.round(v * 100) / 100));
}

export interface Slice { index: number; value: number; fraction: number; start: number; end: number }

/** Pie slices from the server's values; only positive values get a slice (the server already reports the rest). */
export function pieSlices(values: Values): Slice[] {
  const parts = values.map((v, index) => ({ index, value: v ?? 0 })).filter((p) => p.value > 0);
  const total = parts.reduce((a, p) => a + p.value, 0);
  let angle = -Math.PI / 2;
  return parts.map((p) => {
    const fraction = total ? p.value / total : 0;
    const start = angle;
    angle += fraction * Math.PI * 2;
    return { ...p, fraction, start, end: angle };
  });
}

/** SVG path pieces for a line: a gap (empty value) ends the current piece, so the line is never drawn through it. */
export function linePieces<P extends { x: number; y: number }>(points: (P | null)[]): P[][] {
  const pieces: P[][] = [];
  let cur: P[] = [];
  for (const p of points) {
    if (p) cur.push(p);
    else if (cur.length) { pieces.push(cur); cur = []; }
  }
  if (cur.length) pieces.push(cur);
  return pieces;
}

/** Show Latin digits in the person's chosen digit script (display only; wire values stay Latin). */
export function localizeDigits(text: string, digits: "latin" | "persian" | "arabic"): string {
  if (digits === "latin") return text;
  const set = digits === "persian" ? "۰۱۲۳۴۵۶۷۸۹" : "٠١٢٣٤٥٦٧٨٩";
  return text.replace(/\d/g, (d) => set[Number(d)]!);
}

// ---- the extra payload (ChartData.meta) of the distribution charts; the server writes it, the view reads it here
export interface HistogramMeta { kind: "histogram"; edges: number[]; counts: number[]; total: number; percent: boolean }
export interface Box {
  category: string; n: number; min: number; q1: number; median: number; q3: number; max: number;
  whisker_low: number; whisker_high: number; outliers: number[]; outlier_count: number;
}
export interface BoxMeta { kind: "boxplot"; boxes: Box[] }

const isNumbers = (v: unknown): v is number[] => Array.isArray(v) && v.every((x) => typeof x === "number");

export function asHistogram(meta: Record<string, unknown> | null | undefined): HistogramMeta | null {
  if (!meta || meta.kind !== "histogram" || !isNumbers(meta.edges) || !isNumbers(meta.counts)) return null;
  if (meta.edges.length !== meta.counts.length + 1) return null;
  return { kind: "histogram", edges: meta.edges, counts: meta.counts, total: Number(meta.total ?? 0), percent: meta.percent === true };
}

export function asBoxes(meta: Record<string, unknown> | null | undefined): BoxMeta | null {
  if (!meta || meta.kind !== "boxplot" || !Array.isArray(meta.boxes)) return null;
  const ok = (meta.boxes as Record<string, unknown>[]).every((b) =>
    typeof b.category === "string" && ["n", "min", "q1", "median", "q3", "max", "whisker_low", "whisker_high"].every((k) => typeof b[k] === "number")
    && isNumbers(b.outliers));
  return ok ? { kind: "boxplot", boxes: meta.boxes as Box[] } : null;
}

/** Tick marks that fall inside [lo, hi] (a histogram axis keeps its exact ends). */
export function ticksWithin(lo: number, hi: number, count = 5): number[] {
  return niceTicks(lo, hi, count).ticks.filter((v) => v >= lo - 1e-12 && v <= hi + 1e-12);
}

// ---- heatmap and treemap payloads and arithmetic
export interface HeatmapMeta {
  kind: "heatmap"; rows: string[]; columns: string[]; cells: (number | null)[][];
  min: number | null; max: number | null; aggregate: string; empty_cells: number;
}
export interface TreeNode { name: string; value: number; children: TreeNode[] }
export interface TreemapMeta { kind: "treemap"; total: number; levels: 1 | 2; nodes: TreeNode[] }

export function asHeatmap(meta: Record<string, unknown> | null | undefined): HeatmapMeta | null {
  if (!meta || meta.kind !== "heatmap" || !Array.isArray(meta.rows) || !Array.isArray(meta.columns) || !Array.isArray(meta.cells)) return null;
  const rows = meta.rows as unknown[];
  const cols = meta.columns as unknown[];
  const cells = meta.cells as unknown[];
  const shaped = rows.every((r) => typeof r === "string") && cols.every((c) => typeof c === "string") && cells.length === rows.length
    && cells.every((r) => Array.isArray(r) && r.length === cols.length && r.every((v) => v === null || typeof v === "number"));
  if (!shaped) return null;
  const num = (v: unknown) => (typeof v === "number" ? v : null);
  return { kind: "heatmap", rows: rows as string[], columns: cols as string[], cells: cells as (number | null)[][], min: num(meta.min), max: num(meta.max),
    aggregate: String(meta.aggregate ?? ""), empty_cells: Number(meta.empty_cells ?? 0) };
}

function asNodes(v: unknown, depth: number): TreeNode[] | null {
  if (!Array.isArray(v) || depth > 2) return null;
  const out: TreeNode[] = [];
  for (const raw of v as Record<string, unknown>[]) {
    if (typeof raw.name !== "string" || typeof raw.value !== "number" || !(raw.value > 0)) return null;
    const kids = raw.children === undefined ? [] : asNodes(raw.children, depth + 1);
    if (kids === null) return null;
    out.push({ name: raw.name, value: raw.value, children: kids });
  }
  return out;
}

export function asTreemap(meta: Record<string, unknown> | null | undefined): TreemapMeta | null {
  if (!meta || meta.kind !== "treemap") return null;
  const nodes = asNodes(meta.nodes, 1);
  return nodes ? { kind: "treemap", total: Number(meta.total ?? 0), levels: meta.levels === 2 ? 2 : 1, nodes } : null;
}

/** Cell colour as an accent fill with an opacity: one hue from low to high; two hues (blue-ish / orange) when values cross zero. */
export function heatFill(v: number, min: number, max: number): { fill: string; opacity: number } {
  if (min < 0 && max > 0) {
    return v >= 0 ? { fill: "var(--chart-div-pos)", opacity: 0.12 + 0.88 * Math.min(1, v / max) } : { fill: "var(--chart-div-neg)", opacity: 0.12 + 0.88 * Math.min(1, v / min) };
  }
  const span = max - min;
  const t = span > 0 ? (v - min) / span : 1;
  return { fill: "var(--chart-seq-hi)", opacity: 0.1 + 0.9 * Math.min(1, Math.max(0, t)) };
}

export interface Rect { x: number; y: number; w: number; h: number }

/**
 * Squarified treemap (Bruls, Huizing, van Wijk): rectangles whose areas are proportional to `values` and that tile
 * `rect` exactly. Values must be positive; the result keeps the input order (bigger first gives the best shapes).
 */
export function squarify(values: number[], rect: Rect): Rect[] {
  const total = values.reduce((a, v) => a + v, 0);
  if (!values.length || !(total > 0) || !(rect.w > 0) || !(rect.h > 0)) return values.map(() => ({ x: rect.x, y: rect.y, w: 0, h: 0 }));
  const scale = (rect.w * rect.h) / total;
  const areas = values.map((v) => v * scale);
  const out: Rect[] = new Array<Rect>(values.length);
  let { x, y, w, h } = rect;
  let i = 0;
  const worst = (row: number[], side: number): number => {
    const s = row.reduce((a, b) => a + b, 0);
    const max = Math.max(...row);
    const min = Math.min(...row);
    return Math.max((side * side * max) / (s * s), (s * s) / (side * side * min));
  };
  while (i < areas.length) {
    const side = Math.min(w, h);
    const row = [areas[i]!];
    let j = i + 1;
    while (j < areas.length && worst([...row, areas[j]!], side) <= worst(row, side)) row.push(areas[j++]!);
    const sum = row.reduce((a, b) => a + b, 0);
    if (w >= h) { // lay the row as a column on the left
      const cw = sum / h;
      let cy = y;
      row.forEach((a, k) => { const ch = a / cw; out[i + k] = { x, y: cy, w: cw, h: ch }; cy += ch; });
      x += cw; w -= cw;
    } else { // lay the row along the top
      const rh = sum / w;
      let cx = x;
      row.forEach((a, k) => { const cw = a / rh; out[i + k] = { x: cx, y, w: cw, h: rh }; cx += cw; });
      y += rh; h -= rh;
    }
    i = j;
  }
  return out;
}

/** Shrink a rectangle by `by` on every side (never below zero size). */
export function inset(r: Rect, by: number): Rect {
  const dx = Math.min(by, r.w / 2);
  const dy = Math.min(by, r.h / 2);
  return { x: r.x + dx, y: r.y + dy, w: r.w - 2 * dx, h: r.h - 2 * dy };
}

// ---- waterfall payload
export type StepKind = "increase" | "decrease" | "zero" | "total" | "final";
export interface WaterfallStep { name: string; delta: number; start: number; end: number; type: StepKind }
export interface WaterfallMeta { kind: "waterfall"; steps: WaterfallStep[]; total: number; final: boolean }
const STEP_KINDS: string[] = ["increase", "decrease", "zero", "total", "final"];

export function asWaterfall(meta: Record<string, unknown> | null | undefined): WaterfallMeta | null {
  if (!meta || meta.kind !== "waterfall" || !Array.isArray(meta.steps)) return null;
  const ok = (meta.steps as Record<string, unknown>[]).every((x) =>
    typeof x.name === "string" && typeof x.delta === "number" && typeof x.start === "number" && typeof x.end === "number"
    && typeof x.type === "string" && STEP_KINDS.includes(x.type));
  return ok ? { kind: "waterfall", steps: meta.steps as WaterfallStep[], total: Number(meta.total ?? 0), final: meta.final === true } : null;
}

/** The value range a waterfall has to show: every bar's ends and the zero line. */
export function waterfallExtent(steps: WaterfallStep[]): { lo: number; hi: number } {
  let lo = 0;
  let hi = 0;
  for (const st of steps) { lo = Math.min(lo, st.start, st.end); hi = Math.max(hi, st.start, st.end); }
  return { lo, hi };
}

/** "+12", "−3.5" (a real minus sign), "0": the change as people write it. */
export function signed(v: number, format: (n: number) => string): string {
  return v > 0 ? `+${format(v)}` : v < 0 ? `\u2212${format(Math.abs(v))}` : format(0);
}
