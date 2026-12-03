import type { ChartSpec } from "@contracts";
import { describe, expect, it } from "vitest";
import { asBoxes, asHistogram, ticksWithin, buildSegments, compact, linePieces, niceTicks, pickLabelIndexes, pieSlices, shorten, stackMode, valueRange } from "./chartLayout";

const spec = (type: ChartSpec["type"], options: Partial<ChartSpec["options"]> = {}): ChartSpec => ({
  schema_version: 1, document_id: "d", type, source: { kind: "data_table", table_id: "t" }, series: [{ value_col: 1 }],
  options: { stacked: false, legend: true, ...options },
});

describe("stackMode", () => {
  it("is none for lines, pies and scatter whatever the options say", () => {
    for (const t of ["line", "pie", "scatter"] as const) expect(stackMode(spec(t, { stacked: true, stack: "percent" }))).toBe("none");
  });
  it("uses `stack`, falling back to the old `stacked` flag", () => {
    expect(stackMode(spec("bar", { stacked: true }))).toBe("stacked");
    expect(stackMode(spec("area", { stacked: true, stack: "percent" }))).toBe("percent");
    expect(stackMode(spec("bar", { stacked: true, stack: "none" }))).toBe("none");
    expect(stackMode(spec("bar"))).toBe("none");
  });
});

describe("buildSegments", () => {
  it("plain: each value spans from zero to itself, empty stays empty", () => {
    const s = buildSegments([[3, -2, null]], "none");
    expect(s[0]).toEqual([{ v: 3, lo: 0, hi: 3 }, { v: -2, lo: -2, hi: 0 }, null]);
  });
  it("stacked: positives pile up, negatives pile down, they never overlap", () => {
    const s = buildSegments([[2], [-1], [3], [-4]], "stacked");
    expect(s.map((r) => [r[0]!.lo, r[0]!.hi])).toEqual([[0, 2], [-1, 0], [2, 5], [-5, -1]]);
  });
  it("stacked: an empty value adds nothing and is not drawn", () => {
    const s = buildSegments([[2], [null], [3]], "stacked");
    expect(s[1]![0]).toBeNull();
    expect(s[2]![0]).toEqual({ v: 3, lo: 2, hi: 5 });
  });
  it("percent: every category adds up to 100 and keeps the real value", () => {
    const s = buildSegments([[1, 0], [3, 0]], "percent");
    expect(s[0]![0]).toEqual({ v: 1, lo: 0, hi: 25 });
    expect(s[1]![0]).toEqual({ v: 3, lo: 25, hi: 100 });
    expect(s[1]![1]).toEqual({ v: 0, lo: 0, hi: 0 }); // all zero: no division by zero
  });
  it("handles no data", () => {
    expect(buildSegments([], "none")).toEqual([]);
  });
});

describe("niceTicks", () => {
  it("covers the range with round steps", () => {
    expect(niceTicks(0, 97)).toEqual({ ticks: [0, 20, 40, 60, 80, 100], lo: 0, hi: 100 });
    expect(niceTicks(-3, 7)).toEqual({ ticks: [-4, -2, 0, 2, 4, 6, 8], lo: -4, hi: 8 });
  });
  it("copes with a single value, zero, tiny and non-finite ranges", () => {
    expect(niceTicks(5, 5).ticks).toContain(5);
    expect(niceTicks(0, 0).ticks.length).toBeGreaterThan(1);
    expect(niceTicks(0, 0.0003).ticks.at(-1)).toBeCloseTo(0.0003, 6);
    expect(niceTicks(NaN, 3)).toEqual({ ticks: [0, 1], lo: 0, hi: 1 });
  });
  it("has no floating point noise", () => {
    expect(niceTicks(0, 0.3).ticks).toEqual([0, 0.1, 0.2, 0.3]);
  });
});

describe("valueRange", () => {
  it("bars include zero, lines do not have to", () => {
    const segs = buildSegments([[100, 120]], "none");
    expect(valueRange(segs, "none", true)).toEqual({ lo: 0, hi: 120 });
    expect(valueRange([[{ v: 100, lo: 100, hi: 100 }, { v: 120, lo: 120, hi: 120 }]], "none", false)).toEqual({ lo: 100, hi: 120 });
  });
  it("percent is at least 0..100", () => {
    expect(valueRange(buildSegments([[1], [1]], "percent"), "percent", true)).toEqual({ lo: 0, hi: 100 });
  });
  it("no data gives a harmless range", () => {
    expect(valueRange([[null]], "none", true)).toEqual({ lo: 0, hi: 1 });
  });
});

describe("labels and numbers", () => {
  it("picks evenly spaced labels, always the first", () => {
    expect(pickLabelIndexes(5, 8)).toEqual([0, 1, 2, 3, 4]);
    expect(pickLabelIndexes(20, 8)).toEqual([0, 3, 6, 9, 12, 15, 18]);
    expect(pickLabelIndexes(0, 8)).toEqual([]);
  });
  it("shortens by characters, not bytes", () => {
    expect(shorten("abcdef", 4)).toBe("abc…");
    expect(shorten("خرید", 10)).toBe("خرید");
  });
  it("compacts axis numbers", () => {
    expect([compact(950), compact(1500), compact(2_300_000), compact(-4000), compact(0.125)]).toEqual(["950", "1.5k", "2.3M", "-4k", "0.13"]);
  });
});

describe("pieSlices", () => {
  it("covers the full circle and ignores zero and empty values", () => {
    const s = pieSlices([1, 0, null, 3]);
    expect(s.map((x) => x.index)).toEqual([0, 3]);
    expect(s[0]!.fraction).toBeCloseTo(0.25);
    expect(s[1]!.end - s[0]!.start).toBeCloseTo(Math.PI * 2);
  });
  it("is empty without positive values", () => {
    expect(pieSlices([0, null, -1])).toEqual([]);
  });
});

describe("linePieces", () => {
  it("breaks the line at a gap", () => {
    const p = (x: number) => ({ x, y: x });
    expect(linePieces([p(0), p(1), null, p(3), null, null, p(6)])).toEqual([[p(0), p(1)], [p(3)], [p(6)]]);
    expect(linePieces([null])).toEqual([]);
  });
});

describe("localizeDigits", () => {
  it("changes digits only", async () => {
    const { localizeDigits } = await import("./chartLayout");
    expect(localizeDigits("1.5k 20%", "persian")).toBe("۱.۵k ۲۰%");
    expect(localizeDigits("12", "arabic")).toBe("١٢");
    expect(localizeDigits("12", "latin")).toBe("12");
  });
});

describe("distribution payloads", () => {
  const box = { category: "a", n: 5, min: 1, q1: 2, median: 3, q3: 4, max: 9, whisker_low: 1, whisker_high: 5, outliers: [9], outlier_count: 1 };
  it("reads a histogram payload and refuses a malformed one instead of drawing nonsense", () => {
    expect(asHistogram({ kind: "histogram", edges: [0, 5, 10], counts: [3, 4], total: 7, percent: false })).toMatchObject({ counts: [3, 4], total: 7 });
    expect(asHistogram({ kind: "histogram", edges: [0, 5], counts: [3, 4] })).toBeNull(); // edges must be one longer than counts
    expect(asHistogram({ kind: "boxplot" })).toBeNull();
    expect(asHistogram(null)).toBeNull();
    expect(asHistogram({ kind: "histogram", edges: ["a"], counts: [] })).toBeNull();
  });
  it("reads box plot payloads and refuses incomplete boxes", () => {
    expect(asBoxes({ kind: "boxplot", boxes: [box] })?.boxes).toHaveLength(1);
    expect(asBoxes({ kind: "boxplot", boxes: [{ ...box, q1: "x" }] })).toBeNull();
    expect(asBoxes({ kind: "boxplot", boxes: [{ ...box, outliers: "none" }] })).toBeNull();
    expect(asBoxes(undefined)).toBeNull();
  });
  it("keeps axis ticks inside the data range", () => {
    expect(ticksWithin(0, 40, 6).every((v) => v >= 0 && v <= 40)).toBe(true);
    expect(ticksWithin(3, 17, 5)).toEqual([5, 10, 15]);
  });
});

import { asHeatmap, asTreemap, heatFill, inset, squarify, type Rect } from "./chartLayout";

describe("squarify", () => {
  const area = (r: Rect) => r.w * r.h;
  const overlap = (a: Rect, b: Rect) => Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x) > 1e-6 && Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y) > 1e-6;
  const box: Rect = { x: 10, y: 20, w: 360, h: 220 };
  const sets = [[6, 6, 4, 3, 2, 2, 1], [100, 1, 1, 1], [5], [3, 3, 3, 3, 3, 3, 3, 3, 3], [1000, 400, 90, 40, 2, 1, 1, 1]];

  it("tiles the rectangle exactly: areas add up and are proportional to the values", () => {
    for (const vals of sets) {
      const rects = squarify(vals, box);
      expect(rects.reduce((a, r) => a + area(r), 0)).toBeCloseTo(area(box), 6);
      const total = vals.reduce((a, v) => a + v, 0);
      rects.forEach((r, i) => expect(area(r) / area(box)).toBeCloseTo(vals[i]! / total, 8));
    }
  });
  it("keeps every box inside the rectangle and no two boxes overlap", () => {
    for (const vals of sets) {
      const rects = squarify(vals, box);
      for (const r of rects) {
        expect(r.x).toBeGreaterThanOrEqual(box.x - 1e-6); expect(r.y).toBeGreaterThanOrEqual(box.y - 1e-6);
        expect(r.x + r.w).toBeLessThanOrEqual(box.x + box.w + 1e-6); expect(r.y + r.h).toBeLessThanOrEqual(box.y + box.h + 1e-6);
      }
      for (let i = 0; i < rects.length; i++) for (let j = i + 1; j < rects.length; j++) expect(overlap(rects[i]!, rects[j]!)).toBe(false);
    }
  });
  it("keeps the input order and makes reasonably square boxes for even values", () => {
    const rects = squarify([3, 3, 3, 3], { x: 0, y: 0, w: 100, h: 100 });
    expect(rects).toHaveLength(4);
    for (const r of rects) expect(Math.max(r.w / r.h, r.h / r.w)).toBeLessThan(2.01);
  });
  it("a single value fills everything; nothing to place or no room gives empty boxes, not NaN", () => {
    expect(squarify([5], box)).toEqual([box]);
    expect(squarify([], box)).toEqual([]);
    expect(squarify([1, 2], { x: 0, y: 0, w: 0, h: 10 })).toEqual([{ x: 0, y: 0, w: 0, h: 0 }, { x: 0, y: 0, w: 0, h: 0 }]);
    expect(squarify([0, 0], box).every((r) => r.w === 0)).toBe(true);
  });
  it("inset shrinks evenly and never goes negative", () => {
    expect(inset({ x: 0, y: 0, w: 10, h: 10 }, 2)).toEqual({ x: 2, y: 2, w: 6, h: 6 });
    expect(inset({ x: 0, y: 0, w: 2, h: 10 }, 5)).toEqual({ x: 1, y: 5, w: 0, h: 0 });
  });
});

describe("heatmap and treemap payloads", () => {
  it("reads a well-formed heatmap and refuses a ragged one", () => {
    const ok = { kind: "heatmap", rows: ["a", "b"], columns: ["x"], cells: [[1], [null]], min: 1, max: 1, aggregate: "sum", empty_cells: 1 };
    expect(asHeatmap(ok)).toMatchObject({ rows: ["a", "b"], cells: [[1], [null]] });
    expect(asHeatmap({ ...ok, cells: [[1, 2], [null, 1]] })).toBeNull();
    expect(asHeatmap({ ...ok, cells: [[1]] })).toBeNull();
    expect(asHeatmap({ ...ok, cells: [["x"], [1]] })).toBeNull();
    expect(asHeatmap({ kind: "treemap" })).toBeNull();
    expect(asHeatmap({ ...ok, min: null, max: null, rows: [], cells: [] })).toMatchObject({ min: null });
  });
  it("reads a treemap with one or two levels and refuses non-positive or deeper nodes", () => {
    const nodes = [{ name: "a", value: 3, children: [{ name: "x", value: 3 }] }, { name: "b", value: 1, children: [] }];
    expect(asTreemap({ kind: "treemap", total: 4, levels: 2, nodes })?.nodes[0]!.children).toHaveLength(1);
    expect(asTreemap({ kind: "treemap", nodes: [{ name: "a", value: 0 }] })).toBeNull();
    expect(asTreemap({ kind: "treemap", nodes: [{ name: "a", value: 1, children: [{ name: "x", value: 1, children: [{ name: "y", value: 1 }] }] }] })).toBeNull();
    expect(asTreemap({ kind: "treemap" })).toBeNull();
  });
});

describe("heatFill", () => {
  it("is darker for bigger values on one hue", () => {
    expect(heatFill(0, 0, 10).opacity).toBeLessThan(heatFill(10, 0, 10).opacity);
    expect(heatFill(10, 0, 10).opacity).toBeCloseTo(1);
    expect(heatFill(5, 5, 5).opacity).toBe(1); // a single value is not "low"
  });
  it("uses two hues when values cross zero, each darker away from zero", () => {
    const pos = heatFill(8, -4, 8);
    const neg = heatFill(-4, -4, 8);
    expect(pos.fill).not.toBe(neg.fill);
    expect(heatFill(1, -4, 8).opacity).toBeLessThan(pos.opacity);
    expect(neg.opacity).toBeCloseTo(1);
  });
});

import { asWaterfall, signed, waterfallExtent, type StepKind } from "./chartLayout";

describe("waterfall helpers", () => {
  const step = (name: string, start: number, end: number, type = "increase") => ({ name, delta: end - start, start, end, type: type as StepKind });
  it("reads a well-formed payload and refuses an unknown step kind or a missing number", () => {
    expect(asWaterfall({ kind: "waterfall", steps: [step("a", 0, 5)], total: 5, final: false })?.steps).toHaveLength(1);
    expect(asWaterfall({ kind: "waterfall", steps: [step("a", 0, 5, "sideways")] })).toBeNull();
    expect(asWaterfall({ kind: "waterfall", steps: [{ name: "a", delta: 1, start: 0 }] })).toBeNull();
    expect(asWaterfall({ kind: "histogram" })).toBeNull();
    expect(asWaterfall({ kind: "waterfall", steps: [] })?.steps).toEqual([]);
  });
  it("the extent always includes zero and every bar end, also when the total goes negative", () => {
    expect(waterfallExtent([step("a", 0, 100), step("b", 100, 60, "decrease")])).toEqual({ lo: 0, hi: 100 });
    expect(waterfallExtent([step("a", 0, -5, "decrease"), step("b", -5, -8, "decrease")])).toEqual({ lo: -8, hi: 0 });
    expect(waterfallExtent([])).toEqual({ lo: 0, hi: 0 });
  });
  it("writes changes with a sign and a real minus", () => {
    const f = (n: number) => String(n);
    expect([signed(12, f), signed(-3.5, f), signed(0, f)]).toEqual(["+12", "\u22123.5", "0"]);
  });
});
