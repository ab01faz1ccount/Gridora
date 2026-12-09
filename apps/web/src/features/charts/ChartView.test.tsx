import type { ChartData, ChartSpec } from "@contracts";
import { render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { usePrefs } from "@/state/prefs";
import { ChartView, noteKey } from "./ChartView";

beforeEach(() => usePrefs.setState({ digits: "latin", locale: "en" }));

const spec = (type: ChartSpec["type"], options: Partial<ChartSpec["options"]> = {}): ChartSpec => ({
  schema_version: 1, document_id: "w", type, title: "T", source: { kind: "data_table", table_id: "t" },
  series: [{ value_col: 1 }], options: { stacked: false, legend: true, ...options },
});
const bars: ChartData = { categories: ["a", "b", "c"], series: [{ name: "s1", values: [4, null, -2] }, { name: "s2", values: [1, 2, 3] }] };
const shapes = (c: HTMLElement, sel: string) => c.querySelectorAll(sel);
/** What a mark's tooltip says, as plain lines: the heading, then "name: value" per row, then the footer. */
const tipOf = (el: Element | null | undefined): string => {
  const t = JSON.parse(el?.getAttribute("data-tip") ?? "{}") as { h?: string; rows?: { k?: string; v: string }[]; f?: string };
  return [t.h, ...(t.rows ?? []).map((r) => (r.k ? `${r.k}: ${r.v}` : r.v)), t.f].filter((x) => x !== undefined).join("\n");
};
const tips = (c: HTMLElement) => [...c.querySelectorAll("[data-tip]")].map((e) => tipOf(e));

describe("ChartView", () => {
  it("draws nothing for empty data (no crash)", () => {
    const { container } = render(<ChartView spec={spec("bar")} data={{ categories: [], series: [] }} />);
    expect(shapes(container, "svg").length).toBe(0);
  });

  it("an empty value is not drawn as a zero-height bar", () => {
    const { container } = render(<ChartView spec={spec("bar")} data={bars} />);
    expect(shapes(container, "rect").length).toBe(5); // 6 cells, one empty
    expect(tips(container).some((t) => t.startsWith("b\ns1"))).toBe(false);
  });

  it("a line breaks at an empty value instead of dropping to zero", () => {
    const d: ChartData = { categories: ["a", "b", "c", "d"], series: [{ name: "s", values: [1, 2, null, 4] }] };
    const { container } = render(<ChartView spec={spec("line")} data={d} />);
    expect(shapes(container, "path").length).toBe(1); // 1-2 is a line; the lone 4 is only a marker
    expect(shapes(container, "circle").length).toBe(3);
  });

  it("stacked bars with mixed signs do not overlap", () => {
    const { container } = render(<ChartView spec={spec("bar", { stack: "stacked" })} data={{ categories: ["a"], series: [{ name: "p", values: [3] }, { name: "n", values: [-2] }] }} />);
    const [up, down] = [...shapes(container, "rect")].map((r) => ({ y: Number(r.getAttribute("y")), h: Number(r.getAttribute("height")) }));
    expect(up!.y + up!.h).toBeLessThanOrEqual(down!.y + 0.001); // the negative bar starts where the positive one ends (the zero line)
  });

  it("percent stacks tell the share in the tooltip", () => {
    const d: ChartData = { categories: ["a"], series: [{ name: "x", values: [1] }, { name: "y", values: [3] }] };
    const { container } = render(<ChartView spec={spec("bar", { stack: "percent" })} data={d} />);
    expect(tips(container)).toEqual(["a\nx: 1 (25%)", "a\ny: 3 (75%)"]);
  });

  it("horizontal bars put categories on the vertical axis and grow with their number", () => {
    const many: ChartData = { categories: Array.from({ length: 30 }, (_, i) => `c${i}`), series: [{ name: "s", values: Array.from({ length: 30 }, (_, i) => i + 1) }] };
    const { container } = render(<ChartView spec={spec("bar", { orientation: "horizontal" })} data={many} />);
    const vb = container.querySelector("svg")!.getAttribute("viewBox")!.split(" ").map(Number);
    expect(vb[3]).toBeGreaterThan(220);
    const widths = [...shapes(container, "rect")].map((r) => Number(r.getAttribute("width")));
    expect(widths[29]).toBeGreaterThan(widths[0]!);
  });

  it("uses the server's labels (e.g. Jalali dates) for the category axis and tooltips", () => {
    const d: ChartData = { categories: ["2025-03-21", "2025-04-21"], labels: ["1404/01", "1404/02"], categories_kind: "time", series: [{ name: "s", values: [1, 2] }] };
    const { container } = render(<ChartView spec={spec("line")} data={d} />);
    expect(container.textContent).toContain("1404/01");
    expect(container.textContent).not.toContain("2025-03-21");
  });

  it("shows axis titles and a legend only with several series", () => {
    const { container, rerender } = render(<ChartView spec={spec("bar", { axis_titles: { x: "Month", y: "Sales" } })} data={bars} />);
    expect(container.textContent).toContain("Month");
    expect(container.textContent).toContain("Sales");
    expect(shapes(container, ".chart-legend button").length).toBe(2);
    rerender(<ChartView spec={spec("bar")} data={{ categories: ["a"], series: [{ name: "only", values: [1] }] }} />);
    expect(shapes(container, ".chart-legend").length).toBe(0);
  });

  it("scatter draws one point per non-empty pair on a numeric x axis", () => {
    const d: ChartData = { categories: [1, 2, 10], series: [{ name: "y", values: [5, null, 7] }], categories_kind: "number" };
    const { container } = render(<ChartView spec={spec("scatter")} data={d} />);
    expect(shapes(container, "circle").length).toBe(2);
  });

  it("pie shows shares in the legend, can be a donut, and draws a lone slice as a full circle", () => {
    const d: ChartData = { categories: ["a", "b"], series: [{ name: "s", values: [1, 3] }] };
    const { container } = render(<ChartView spec={spec("pie", { donut: true, labels: "percent" })} data={d} />);
    expect(container.querySelector(".chart-legend")!.textContent).toContain("75.0%");
    expect(container.textContent).toContain("25%");
    expect(shapes(container, "path").length).toBe(2);
    const one = render(<ChartView spec={spec("pie")} data={{ categories: ["a"], series: [{ name: "s", values: [5] }] }} />);
    expect(one.container.querySelectorAll("path").length).toBe(1);
  });

  it("uses the person's digits for numbers", () => {
    usePrefs.setState({ digits: "persian" });
    const { container } = render(<ChartView spec={spec("bar", { labels: "value" })} data={{ categories: ["a"], series: [{ name: "s", values: [12] }] }} />);
    expect(container.textContent).toContain("۱۲");
  });
});

describe("distribution charts", () => {
  const hist: ChartData = {
    categories: ["0–5", "5–10", "10–15"], series: [{ name: "v", values: [6, 3, 0] }], categories_kind: "category",
    meta: { kind: "histogram", edges: [0, 5, 10, 15], counts: [6, 3, 0], total: 9, percent: false },
  };
  const box = (extra = {}) => ({ category: "north", n: 12, min: 1, q1: 4, median: 6, q3: 9, max: 30, whisker_low: 1, whisker_high: 14, outliers: [30], outlier_count: 1, ...extra });
  const boxes = (b: unknown[]): ChartData => ({ categories: ["g"], series: [{ name: "v", values: [6] }], meta: { kind: "boxplot", boxes: b } });

  it("a histogram draws one bar per range, joined side by side, with the share in the tooltip", () => {
    const { container } = render(<ChartView spec={spec("histogram")} data={hist} />);
    const bars = [...container.querySelectorAll("rect")];
    expect(bars).toHaveLength(3);
    expect(tipOf(bars[0])).toBe("0–5\nCount: 6\nShare of total: 66.67%");
    expect(Number(bars[2]!.getAttribute("height"))).toBe(0); // an empty range is an empty slot, not a gap in the axis
    const x = bars.map((b) => Number(b.getAttribute("x")) + Number(b.getAttribute("width")));
    expect(x[0]!).toBeLessThan(Number(bars[1]!.getAttribute("x")) + 1.01);
  });

  it("percent mode labels the axis with %", () => {
    const d = { ...hist, series: [{ name: "v", values: [66.7, 33.3, 0] }], meta: { ...hist.meta, percent: true } };
    const { container } = render(<ChartView spec={spec("histogram", { as_percent: true })} data={d} />);
    expect(container.textContent).toContain("%");
  });

  it("an empty histogram draws nothing and does not crash", () => {
    const d: ChartData = { categories: [], series: [{ name: "v", values: [] }], meta: { kind: "histogram", edges: [], counts: [], total: 0, percent: false } };
    const { container } = render(<ChartView spec={spec("histogram")} data={d} />);
    expect(container.querySelector("svg")).toBeNull();
  });

  it("a box plot draws the box, the whiskers, the median and the unusual values", () => {
    const { container } = render(<ChartView spec={spec("boxplot")} data={boxes([box()])} />);
    expect(container.querySelectorAll(".chart-box")).toHaveLength(1);
    expect(container.querySelectorAll(".chart-box circle")).toHaveLength(1);
    expect(tipOf(container.querySelector(".chart-box"))).toBe(
      "north\nLargest: 30\nThird quartile: 9\nMedian: 6\nFirst quartile: 4\nSmallest: 1\nValues: 12 · Outliers: 1");
    expect(container.textContent).toContain("north");
  });

  it("several groups side by side, a flat box stays visible, no outliers means no points", () => {
    const flat = box({ category: "b", q1: 5, median: 5, q3: 5, whisker_low: 5, whisker_high: 5, min: 5, max: 5, outliers: [], outlier_count: 0, n: 1 });
    const { container } = render(<ChartView spec={spec("boxplot")} data={boxes([box({ outliers: [], outlier_count: 0 }), flat])} />);
    expect(container.querySelectorAll(".chart-box")).toHaveLength(2);
    expect(container.querySelectorAll("circle")).toHaveLength(0);
    const h = Number(container.querySelectorAll(".chart-box rect")[1]!.getAttribute("height"));
    expect(h).toBeGreaterThanOrEqual(1);
  });

  it("a payload it does not understand draws nothing instead of a wrong chart", () => {
    expect(render(<ChartView spec={spec("boxplot")} data={boxes([{ nope: 1 }])} />).container.querySelector("svg")).toBeNull();
    expect(render(<ChartView spec={spec("histogram")} data={{ ...hist, meta: { kind: "histogram" } }} />).container.querySelector("svg")).toBeNull();
  });

  it("says when groups are small or unusual values are limited", () => {
    const d: ChartData = { ...boxes([box()]), notes: [{ code: "small_sample", params: { count: 2, minimum: 5 } }, { code: "outliers_limited", params: { shown: 300, total: 900 } }] };
    render(<ChartView spec={spec("boxplot")} data={d} />);
    expect(screen.getAllByRole("listitem").map((l) => l.textContent)).toEqual([
      "2 groups have fewer than 5 values, so their boxes are only rough.", "Showing 300 of 900 unusual values (the most extreme ones).",
    ]);
  });
});

describe("heatmap and treemap", () => {
  const heat = (extra = {}): ChartData => ({
    categories: ["a", "b"], series: [{ name: "x", values: [1, null] }, { name: "y", values: [2, 8] }],
    meta: { kind: "heatmap", rows: ["a", "b"], columns: ["x", "y"], cells: [[1, 2], [null, 8]], min: 1, max: 8, aggregate: "sum", empty_cells: 1, ...extra },
  });
  const tree = (extra = {}): ChartData => ({
    categories: ["big", "small"], series: [{ name: "v", values: [75, 25] }],
    meta: { kind: "treemap", total: 100, levels: 2, nodes: [
      { name: "big", value: 75, children: [{ name: "one", value: 50 }, { name: "two", value: 25 }] },
      { name: "small", value: 25, children: [{ name: "only", value: 25 }] },
    ], ...extra },
  });

  it("a heatmap draws one cell per pair; a missing pair is a quiet empty cell, not a zero", () => {
    const { container } = render(<ChartView spec={spec("heatmap")} data={heat()} />);
    const cells = [...container.querySelectorAll("rect")].filter((r) => r.querySelector("title") || r.hasAttribute("data-tip"));
    expect(cells).toHaveLength(4);
    const titles = cells.map((c) => (c.hasAttribute("data-tip") ? tipOf(c) : c.querySelector("title")!.textContent));
    expect(titles).toEqual(["a × x\nValue: 1", "a × y\nValue: 2", "b × x: no data", "b × y\nValue: 8"]);
    expect(Number(cells[2]!.getAttribute("fill-opacity"))).toBeLessThan(0.1);
  });

  it("bigger values are darker and the colour key shows the range", () => {
    const { container } = render(<ChartView spec={spec("heatmap")} data={heat()} />);
    const op = (i: number) => Number([...container.querySelectorAll("rect")].filter((r) => r.querySelector("title") || r.hasAttribute("data-tip"))[i]!.getAttribute("fill-opacity"));
    expect(op(3)).toBeGreaterThan(op(0));
    expect(container.querySelector("linearGradient")).not.toBeNull();
    expect(container.textContent).toContain("8");
  });

  it("values are written in the cells only when asked and when they fit", () => {
    expect(render(<ChartView spec={spec("heatmap")} data={heat()} />).container.querySelectorAll(".chart-value")).toHaveLength(0);
    const shown = render(<ChartView spec={spec("heatmap", { labels: "value" })} data={heat()} />).container;
    expect(shown.querySelectorAll(".chart-value")).toHaveLength(3);
  });

  it("a heatmap with no rows or a malformed payload draws nothing", () => {
    expect(render(<ChartView spec={spec("heatmap")} data={heat({ rows: [], cells: [] })} />).container.querySelector("svg")).toBeNull();
    expect(render(<ChartView spec={spec("heatmap")} data={heat({ cells: [[1]] })} />).container.querySelector("svg")).toBeNull();
  });

  it("a treemap gives each box an area in proportion to its value, children inside their parent", () => {
    const { container } = render(<ChartView spec={spec("treemap")} data={tree()} />);
    const byTitle = (t: string) => [...container.querySelectorAll("rect")].find((r) => tipOf(r).startsWith(t))!;
    const area = (r: Element) => Number(r.getAttribute("width")) * Number(r.getAttribute("height"));
    const big = byTitle("big\n");
    const small = byTitle("small\n");
    expect(area(big) / area(small)).toBeGreaterThan(2.5); // 75 : 25, less the margins
    const one = byTitle("big / one\n");
    const bx = Number(big.getAttribute("x")); const by = Number(big.getAttribute("y"));
    expect(Number(one.getAttribute("x"))).toBeGreaterThanOrEqual(bx);
    expect(Number(one.getAttribute("y"))).toBeGreaterThanOrEqual(by);
    expect(Number(one.getAttribute("x")) + Number(one.getAttribute("width"))).toBeLessThanOrEqual(bx + Number(big.getAttribute("width")) + 0.01);
    expect(tipOf(byTitle("big / one\n"))).toBe("big / one\nValue: 50\nShare of total: 50%");
  });

  it("a one-level treemap and an empty or malformed one", () => {
    const one: ChartData = { categories: ["a"], series: [{ name: "v", values: [4] }], meta: { kind: "treemap", total: 4, levels: 1, nodes: [{ name: "a", value: 4, children: [] }] } };
    expect(render(<ChartView spec={spec("treemap")} data={one} />).container.querySelectorAll("rect")).toHaveLength(1);
    expect(render(<ChartView spec={spec("treemap")} data={tree({ nodes: [] })} />).container.querySelector("svg")).toBeNull();
    expect(render(<ChartView spec={spec("treemap")} data={tree({ nodes: [{ name: "x", value: -1 }] })} />).container.querySelector("svg")).toBeNull();
  });

  it("says what was left out in plain words, including per axis", () => {
    const d: ChartData = { ...tree(), notes: [
      { code: "zero_values", params: { count: 2 } }, { code: "categories_limited", params: { shown: 5, total: 40, axis: "columns" } },
      { code: "other_merged", params: { count: 3, axis: "children" } }, { code: "categories_limited", params: { shown: 5, total: 40 } },
    ] };
    render(<ChartView spec={spec("treemap")} data={d} />);
    expect(screen.getAllByRole("listitem").map((l) => l.textContent)).toEqual([
      "2 values of zero have no area and were left out.", "Showing 5 of 40 columns.", "3 smaller parts are added together as “Other”.", "Showing 5 of 40 categories.",
    ]);
  });
});

describe("waterfall", () => {
  const st = (name: string, start: number, end: number, type: string) => ({ name, delta: end - start, start, end, type });
  const wf = (steps: unknown[], extra = {}): ChartData => ({ categories: (steps as { name: string }[]).map((x) => x.name), series: [{ name: "v", values: [] }],
    meta: { kind: "waterfall", steps, total: 0, final: false, ...extra } });
  const STEPS = [st("Start", 0, 100, "increase"), st("Costs", 100, 70, "decrease"), st("Σ", 0, 70, "final")];

  it("draws a bar per step floating between where it starts and ends, joined by connectors", () => {
    const { container } = render(<ChartView spec={spec("waterfall")} data={wf(STEPS)} />);
    const bars = [...container.querySelectorAll("rect")];
    expect(bars).toHaveLength(3);
    const top = (r: Element) => Number(r.getAttribute("y"));
    const bottom = (r: Element) => top(r) + Number(r.getAttribute("height"));
    expect(top(bars[1]!)).toBeCloseTo(top(bars[0]!), 1); // the decrease hangs from where the increase ended
    expect(bottom(bars[0]!)).toBeCloseTo(bottom(bars[2]!), 1); // the total stands on the same zero line
    expect(container.querySelectorAll("line[stroke-dasharray]")).toHaveLength(2);
  });

  it("increases, decreases and totals are told apart by colour and by words in the tooltip", () => {
    const { container } = render(<ChartView spec={spec("waterfall")} data={wf(STEPS)} />);
    const fills = [...container.querySelectorAll("rect")].map((r) => r.getAttribute("fill"));
    expect(new Set(fills).size).toBe(3);
    expect(tips(container)).toEqual(["Start\nIncrease: +100\nRunning total: 100", "Costs\nDecrease: \u221230\nRunning total: 70", "Total\nTotal: 70"]);
    expect(screen.getAllByText(/Increase|Decrease|Total/).length).toBeGreaterThanOrEqual(3);
  });

  it("goes below zero without breaking, and a zero change is still a visible mark", () => {
    const { container } = render(<ChartView spec={spec("waterfall")} data={wf([st("a", 0, -5, "decrease"), st("b", -5, -5, "zero"), st("c", -5, 2, "increase")])} />);
    const bars = [...container.querySelectorAll("rect")];
    expect(bars).toHaveLength(3);
    expect(Number(bars[1]!.getAttribute("height"))).toBeGreaterThanOrEqual(1.5);
    for (const b of bars) expect(Number.isFinite(Number(b.getAttribute("y")))).toBe(true);
  });

  it("values are written on the bars only when asked, with signs", () => {
    expect(render(<ChartView spec={spec("waterfall")} data={wf(STEPS)} />).container.querySelectorAll(".chart-value")).toHaveLength(0);
    const { container } = render(<ChartView spec={spec("waterfall", { labels: "value" })} data={wf(STEPS)} />);
    expect([...container.querySelectorAll(".chart-value")].map((x) => x.textContent)).toEqual(["+100", "\u221230", "70"]);
  });

  it("an empty or malformed payload draws nothing; the final bar is named in the person's language", () => {
    expect(render(<ChartView spec={spec("waterfall")} data={wf([])} />).container.querySelector("svg")).toBeNull();
    expect(render(<ChartView spec={spec("waterfall")} data={wf([{ name: "x" }])} />).container.querySelector("svg")).toBeNull();
    const { container } = render(<ChartView spec={spec("waterfall")} data={wf(STEPS)} />);
    expect(container.textContent).toContain("Total");
    expect(container.textContent).not.toContain("Σ");
  });

  it("says when a step marked as a total is no longer in the data", () => {
    render(<ChartView spec={spec("waterfall")} data={{ ...wf(STEPS), notes: [{ code: "totals_unmatched", params: { count: 1 } }] }} />);
    expect(screen.getByRole("listitem")).toHaveTextContent("1 step(s) marked as a total are not in the data any more.");
  });
});

describe("notes", () => {
  const data: ChartData = {
    categories: ["a"], series: [{ name: "s", values: [1] }],
    notes: [
      { code: "rows_excluded", params: { count: 3, reason: "empty_date" } },
      { code: "categories_limited", params: { shown: 5, total: 40 } },
      { code: "from_a_newer_server", params: {} },
    ],
  };
  it("tells what was left out, in words, and skips codes it does not know", () => {
    render(<ChartView spec={spec("bar")} data={data} />);
    const list = screen.getByRole("list");
    expect(within(list).getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      "3 rows without a date were left out.", "Showing 5 of 40 categories.",
    ]);
  });
  it("every note code the server can send has a message", () => {
    const codes = [["rows_excluded", { reason: "empty_date" }], ["rows_excluded", { reason: "empty_value" }], ["dates_unreadable", {}],
      ["empty_values", {}], ["negative_values", {}], ["categories_limited", {}], ["other_merged", {}], ["sampled", {}], ["extra_series_ignored", {}],
      ["small_sample", {}], ["outliers_limited", {}], ["zero_values", {}], ["totals_unmatched", {}]] as const;
    for (const [code, params] of codes) expect(noteKey({ code, params: { ...params } }), code).toBeDefined();
  });
});

describe("category labels", () => {
  const names = Array.from({ length: 40 }, (_, i) => `نام شمارهٔ ${i + 1}`);
  const many: ChartData = { categories: names, series: [{ name: "سن", values: names.map((_, i) => i + 1) }] };
  it("shows every category, not every other one (vertical and horizontal)", () => {
    for (const orientation of ["vertical", "horizontal"] as const) {
      const { container, unmount } = render(<ChartView spec={spec("bar", { orientation })} data={many} />);
      const texts = [...container.querySelectorAll("svg text")].map((x) => x.textContent ?? "");
      for (const nm of names) expect(texts.some((x) => x.includes(nm.replace(/\d+/, "")) && x.includes(String(names.indexOf(nm) + 1)))).toBe(true);
      unmount();
    }
  });
  it("a crowded vertical chart turns its labels and scrolls sideways instead of skipping any", () => {
    const { container } = render(<ChartView spec={spec("bar", {})} data={many} />);
    expect(container.querySelector(".chart-scroll")).not.toBeNull();
    expect(container.querySelectorAll("svg text[transform*='rotate(-45)']").length).toBe(40);
  });
});
