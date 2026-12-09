import type { ChartColumnProfile, ChartSpec, ChartSuggestion } from "@contracts";
import { describe, expect, it } from "vitest";
import { ApiError } from "@/api/client";
import {
  KINDS, capabilities, withDisplayCalendar, draftFromSuggestion, draftToSpec, isTime, missing, newDraft, problemOf, specToDraft, switchType, type Ctx,
} from "./builderModel";

const col = (index: number, name: string, extra: Partial<ChartColumnProfile> = {}): ChartColumnProfile =>
  ({ index, name, kind: "number", nulls: 0, distinct: 5, ...extra });
const COLS: ChartColumnProfile[] = [
  col(0, "region", { kind: "text", looks_like: "category" }),
  col(1, "sales", { looks_like: "measure", default_aggregate: "sum" }),
  col(2, "age", { looks_like: "measure", default_aggregate: "avg" }),
  col(3, "id", { looks_like: "identifier", default_aggregate: "count" }),
];
const CTX: Ctx = { documentId: "w", source: { kind: "data_table", table_id: "t" }, columns: COLS };
const CATS: ChartColumnProfile[] = [
  col(0, "region", { kind: "text", looks_like: "category", distinct: 4 }), col(1, "month", { kind: "text", looks_like: "category", distinct: 12 }),
  col(2, "sales", { looks_like: "measure", default_aggregate: "sum" }),
];
const DATE_COLS: ChartColumnProfile[] = [
  col(0, "when", { kind: "text", date_text: "jalali", looks_like: "time", distinct: 90 }), col(1, "v", { looks_like: "measure" }),
];

describe("capabilities", () => {
  it("shows each chart type only the controls that mean something for it", () => {
    expect(capabilities("scatter")).toMatchObject({ aggregate: false, sort: false, limit: false, stack: false, splitBy: true, categoryRole: "x" });
    expect(capabilities("pie")).toMatchObject({ multiValues: false, donut: true, stack: false, orientation: false, time: false });
    expect(capabilities("bar")).toMatchObject({ stack: true, orientation: true, labels: true });
    expect(capabilities("line")).toMatchObject({ stack: false, orientation: false });
    expect(capabilities("area").stack).toBe(true);
  });
  it("every kind in the gallery is known", () => {
    for (const k of KINDS) expect(capabilities(k.type)).toBeDefined();
  });
});

describe("newDraft", () => {
  it("fills obvious roles from the profile and leaves identifiers out of the values", () => {
    const d = newDraft("bar", COLS);
    expect([d.category, d.values, d.aggregate]).toEqual([0, [1, 2], "sum"]);
    expect(d.aggregates).toEqual({ 1: "sum", 2: "avg" });
  });
  it("uses the average for a column that is usually averaged, as a hint", () => {
    expect(newDraft("bar", [COLS[0]!, COLS[2]!]).aggregate).toBe("avg");
  });
  it("a column of unique names is a usable axis and its rows are not silently combined", () => {
    const cols = [col(0, "name", { looks_like: "identifier", kind: "text", distinct: 200 }), col(1, "age", { looks_like: "measure", default_aggregate: "avg", distinct: 50 })];
    const d = newDraft("bar", cols);
    expect([d.category, d.values, d.aggregate]).toEqual([0, [1], "none"]);
  });
  it("pie takes one value, scatter takes numbers on both axes and never combines rows", () => {
    expect(newDraft("pie", COLS).values).toEqual([1]);
    const s = newDraft("scatter", COLS);
    expect([s.category, s.values, s.aggregate]).toEqual([1, [2], "none"]);
  });
  it("a date column becomes the axis, with its calendar and a monthly step when there are many dates", () => {
    const d = newDraft("line", DATE_COLS);
    expect([d.category, d.calendar, d.granularity]).toEqual([0, "jalali", "month"]);
    expect(isTime(d, DATE_COLS)).toBe(true);
  });
  it("copes with nothing to go on", () => {
    const d = newDraft("bar", []);
    expect(d.category).toBeNull();
    expect(missing(d)).toEqual(["category", "values"]);
  });
});

describe("draftToSpec", () => {
  it("makes a plain, complete spec for the common case", () => {
    const spec = draftToSpec(newDraft("bar", COLS), CTX);
    expect(spec.series).toEqual([
      { name: "sales", value_col: 1, category_col: 0, aggregate: "sum" },
      { name: "age", value_col: 2, category_col: 0, aggregate: "avg" }, // each column keeps its own default
    ]);
    expect(spec.sort).toBeUndefined();
    expect(spec.limit).toBeUndefined();
    expect(spec.filters).toBeUndefined();
    expect(spec.time).toBeUndefined();
  });
  it("writes only settings that belong to the chart type", () => {
    const d = { ...newDraft("line", COLS), stack: "stacked" as const, orientation: "horizontal" as const, labels: "value" as const, donut: true };
    expect(draftToSpec(d, CTX).options).toEqual({ stacked: false, legend: true, nulls: "gap" });
    const pie = { ...newDraft("pie", COLS), donut: true, labels: "percent" as const, nulls: "zero" as const };
    expect(draftToSpec(pie, CTX).options).toEqual({ stacked: false, legend: true, labels: "percent", donut: true });
  });
  it("scatter has no aggregate and can colour by a column when one y is chosen", () => {
    const d = { ...newDraft("scatter", COLS), splitBy: 0 };
    const spec = draftToSpec(d, CTX);
    expect(spec.series).toEqual([{ name: "age", value_col: 2, category_col: 1 }]);
    expect(spec.series_by).toBe(0);
    expect(draftToSpec({ ...d, values: [1, 2], category: 3 }, CTX).series_by).toBeUndefined();
  });
  it("sort, Top N, stack, orientation and titles are written when chosen", () => {
    const d = {
      ...newDraft("bar", COLS), sortBy: "value" as const, sortDir: "desc" as const, topN: 5, other: true,
      stack: "percent" as const, orientation: "horizontal" as const, axisX: "Region", title: " Sales ",
    };
    const spec = draftToSpec(d, CTX, "c1");
    expect(spec).toMatchObject({ id: "c1", title: "Sales", sort: { by: "value", direction: "desc" }, limit: { top_n: 5, end: "top", other: true } });
    expect(spec.options).toMatchObject({ stacked: true, stack: "percent", orientation: "horizontal", axis_titles: { x: "Region" } });
  });
  it("time settings are written only for a date axis", () => {
    expect(draftToSpec(newDraft("line", DATE_COLS), { ...CTX, columns: DATE_COLS }).time).toEqual({ calendar: "jalali", granularity: "month" });
    expect(draftToSpec(newDraft("bar", COLS), CTX).time).toBeUndefined();
  });
  it("filters: numbers stay numbers, incomplete rows are dropped, empty tests need no value", () => {
    const d = { ...newDraft("bar", COLS), filters: [
      { column: 1, op: "gt" as const, value: "100" }, { column: 0, op: "eq" as const, value: "north" },
      { column: 0, op: "eq" as const, value: "  " }, { column: null, op: "eq" as const, value: "x" },
      { column: 2, op: "is_empty" as const, value: "" },
    ] };
    expect(draftToSpec(d, CTX).filters).toEqual([
      { column: 1, op: "gt", value: 100 }, { column: 0, op: "eq", value: "north" }, { column: 2, op: "is_empty" },
    ]);
  });
});

describe("specToDraft", () => {
  it("round-trips what the builder writes", () => {
    const d = { ...newDraft("bar", COLS), sortBy: "category" as const, topN: 3, stack: "stacked" as const, title: "T", filters: [{ column: 1, op: "ge" as const, value: "5" }] };
    const back = specToDraft(draftToSpec(d, CTX, "x"), COLS);
    expect(back).toMatchObject({ type: "bar", title: "T", category: 0, values: [1, 2], aggregate: "sum", sortBy: "category", topN: 3, stack: "stacked" });
    expect(back.aggregates).toEqual({ 1: "sum", 2: "avg" });
    expect(back.filters).toEqual([{ column: 1, op: "ge", value: "5" }]);
  });
  it("opens charts saved before 0.7 (column names, no new fields, no aggregate)", () => {
    const old: ChartSpec = {
      schema_version: 1, document_id: "w", type: "line", source: CTX.source, options: { stacked: true, legend: false },
      series: [{ value_col: "sales", category_col: "region" }],
    };
    const d = specToDraft(old, COLS);
    expect([d.category, d.values, d.aggregate, d.stack, d.legend]).toEqual([0, [1], "none", "stacked", false]);
  });
  it("a column that is gone becomes empty instead of a wrong one", () => {
    const old: ChartSpec = { schema_version: 1, document_id: "w", type: "bar", source: CTX.source, options: { stacked: false, legend: true },
      series: [{ value_col: "deleted", category_col: 99 }] };
    const d = specToDraft(old, COLS);
    expect(d.category).toBeNull();
    expect(d.values).toEqual([]);
  });
});

describe("draftFromSuggestion", () => {
  it("takes the whole mapping of a suggestion", () => {
    const s: ChartSuggestion = { type: "line", reason: "time_and_number", series: [{ name: "v", value_col: 1, category_col: 0, aggregate: "avg" }],
      time: { calendar: "jalali", granularity: "month" } };
    const d = draftFromSuggestion(s, DATE_COLS);
    expect([d.type, d.category, d.values, d.aggregate, d.calendar, d.granularity]).toEqual(["line", 0, [1], "avg", "jalali", "month"]);
    expect(d.aggregates).toEqual({ 1: "avg" });
  });
  it("carries a Top N suggested for many categories", () => {
    const s: ChartSuggestion = { type: "bar", reason: "category_and_number", series: [{ value_col: 1, category_col: 0, aggregate: "sum" }], limit: { top_n: 15, end: "top", other: false } };
    expect(draftFromSuggestion(s, COLS).topN).toBe(15);
  });
});

describe("problemOf", () => {
  const err = (code: string, path: string, message = "x", hint?: string) =>
    new ApiError({ code: "validation_failed", message, status: 400, details: [{ code, path, message, hint }] });
  const d = newDraft("bar", COLS);
  it("points a type error at the values field and names the column", () => {
    expect(problemOf(err("type_mismatch", "/series/1/value_col"), d, COLS)).toMatchObject({
      field: "values", key: "charts.problem.valueNotNumber", params: { column: "age" },
    });
  });
  it("knows the chart-specific reasons", () => {
    expect(problemOf(err("invalid_param", "/limit/other"), d, COLS)).toMatchObject({ field: "limit", key: "charts.problem.otherNeedsSum" });
    expect(problemOf(err("invalid_param", "/limit"), d, COLS)).toMatchObject({ field: "limit", key: "charts.problem.topNTime" });
    expect(problemOf(err("chart_too_many_categories", "/series/0/category_col"), d, COLS)).toMatchObject({ field: "category", key: "charts.problem.tooManyCategories" });
    expect(problemOf(err("invalid_param", "/series/0/aggregate"), d, COLS)).toMatchObject({ field: "aggregate", key: "charts.problem.scatterAggregate" });
    expect(problemOf(err("invalid_param", "/series_by"), d, COLS)).toMatchObject({ field: "splitBy" });
    expect(problemOf(err("unknown_column", "/filters/0/column"), d, COLS)).toMatchObject({ field: "filters", key: "charts.problem.unknownColumn" });
  });
  it("keeps the server's text and hint for a reason it does not know", () => {
    expect(problemOf(err("something_new", "/series/0/x", "Odd thing", "do this"), d, COLS)).toMatchObject({ field: "other", message: "Odd thing", hint: "do this" });
  });
  it("is not about errors that are not the chart's (network, other types)", () => {
    expect(problemOf(new Error("boom"), d, COLS)).toBeNull();
    expect(problemOf(new ApiError({ code: "network", message: "n", status: 0 }), d, COLS)).toBeNull();
  });
});

describe("switchType", () => {
  it("keeps the title, the filters and the chosen columns when they still fit", () => {
    const d = { ...newDraft("bar", COLS), title: "T", values: [2], filters: [{ column: 1, op: "gt" as const, value: "1" }] };
    const line = switchType(d, "line", COLS, []);
    expect([line.type, line.title, line.category, line.values, line.filters.length]).toEqual(["line", "T", 0, [2], 1]);
  });
  it("drops what the new type cannot use (several values for a pie, bar-only settings)", () => {
    const d = { ...newDraft("bar", COLS), stack: "stacked" as const, values: [1, 2] };
    const pie = switchType(d, "pie", COLS, []);
    expect([pie.values, pie.stack]).toEqual([[1], "none"]);
  });
  it("moving to or from scatter starts from the suggestion or fresh defaults, not from mismatched roles", () => {
    const d = { ...newDraft("bar", COLS), title: "T" };
    const sc = switchType(d, "scatter", COLS, []);
    expect([sc.category, sc.aggregate, sc.title]).toEqual([1, "none", "T"]);
    const sug: ChartSuggestion = { type: "scatter", reason: "two_numbers", series: [{ value_col: 2, category_col: 1 }] };
    expect(switchType(d, "scatter", COLS, [sug]).values).toEqual([2]);
    expect(switchType(sc, "bar", COLS, []).aggregate).toBe("sum");
  });
  it("keeps a per-column choice of how rows are combined", () => {
    const d = { ...newDraft("bar", COLS), aggregates: { 1: "max" as const, 2: "avg" as const } };
    const area = draftToSpec(switchType(d, "area", COLS, []), CTX);
    expect(area.series.map((x) => x.aggregate)).toEqual(["max", "avg"]);
  });
  it("is a no-op for the same type", () => {
    const d = newDraft("bar", COLS);
    expect(switchType(d, "bar", COLS, [])).toBe(d);
  });
});

describe("distribution charts in the builder", () => {
  it("know what they need: one number, no labels column, no combining of rows", () => {
    expect(capabilities("histogram")).toMatchObject({ categoryRole: "none", bins: true, percent: true, aggregate: false, sort: false, limit: false, multiValues: false });
    expect(capabilities("boxplot")).toMatchObject({ categoryRole: "group", outliers: true, sort: true, aggregate: false, multiValues: false });
  });
  it("a histogram needs only a number; a box plot picks a small category as the group if there is one", () => {
    const h = newDraft("histogram", COLS);
    expect([h.category, h.values, h.aggregate]).toEqual([null, [1], "none"]);
    expect(missing(h)).toEqual([]);
    const b = newDraft("boxplot", COLS);
    expect([b.category, b.values]).toEqual([0, [1]]);
    expect(newDraft("boxplot", [COLS[1]!]).category).toBeNull();
    expect(missing(newDraft("boxplot", [COLS[1]!]))).toEqual([]); // the group is optional
    expect(missing(newDraft("histogram", []))).toEqual(["values"]);
  });
  it("writes the spec the server expects, only with the settings of its type", () => {
    const h = { ...newDraft("histogram", COLS), binMode: "count" as const, bins: 12, asPercent: true, title: "T" };
    const spec = draftToSpec(h, CTX);
    expect(spec.series).toEqual([{ name: "sales", value_col: 1 }]);
    expect(spec.options).toEqual({ stacked: false, legend: true, bins: 12, as_percent: true });
    expect(draftToSpec({ ...h, binMode: "width" as const, binWidth: 2.5 }, CTX).options).toMatchObject({ bin_width: 2.5 });
    expect(draftToSpec({ ...h, binMode: "auto" as const }, CTX).options).not.toHaveProperty("bins");
    const b = { ...newDraft("boxplot", COLS), outliers: false };
    expect(draftToSpec(b, CTX).series).toEqual([{ name: "sales", value_col: 1, category_col: 0 }]);
    expect(draftToSpec(b, CTX).options).toMatchObject({ outliers: false });
    expect(draftToSpec(newDraft("boxplot", COLS), CTX).options).not.toHaveProperty("outliers");
    expect(draftToSpec({ ...h, category: 0 }, CTX).series[0]).not.toHaveProperty("category_col"); // a histogram never sends one
  });
  it("round-trips through a saved chart", () => {
    const h = { ...newDraft("histogram", COLS), binMode: "width" as const, binWidth: 5, asPercent: true };
    expect(specToDraft(draftToSpec(h, CTX, "x"), COLS)).toMatchObject({ type: "histogram", binMode: "width", binWidth: 5, asPercent: true, category: null });
    const b = { ...newDraft("boxplot", COLS), outliers: false };
    expect(specToDraft(draftToSpec(b, CTX, "y"), COLS)).toMatchObject({ type: "boxplot", outliers: false, category: 0 });
  });
  it("moving between a bar chart and a histogram starts from sensible roles, and between the two distribution charts keeps the number", () => {
    const bar = { ...newDraft("bar", COLS), title: "T" };
    const h = switchType(bar, "histogram", COLS, []);
    expect([h.type, h.category, h.values, h.title]).toEqual(["histogram", null, [1], "T"]);
    const box = switchType({ ...h, values: [2] }, "boxplot", COLS, []);
    expect(box.values).toEqual([2]);
    expect(switchType(box, "histogram", COLS, []).category).toBeNull();
  });
  it("a suggestion for a histogram carries its column", () => {
    const s: ChartSuggestion = { type: "histogram", reason: "one_number", series: [{ name: "age", value_col: 2 }] };
    const d = draftFromSuggestion(s, COLS);
    expect([d.type, d.values, d.aggregate, d.category]).toEqual(["histogram", [2], "none", null]);
  });
  it("explains bin and group problems in plain words", () => {
    const err = (code: string, path: string) => new ApiError({ code: "validation_failed", message: "x", status: 400, details: [{ code, path, message: "m" }] });
    expect(problemOf(err("invalid_param", "/options/bin_width"), newDraft("histogram", COLS), COLS)).toMatchObject({ field: "bins", key: "charts.problem.bins" });
    expect(problemOf(err("chart_too_many_categories", "/series/0/category_col"), newDraft("boxplot", COLS), COLS)).toMatchObject({ key: "charts.problem.tooManyGroups" });
    expect(problemOf(err("invalid_param", "/series/0/category_col"), newDraft("histogram", COLS), COLS)).toMatchObject({ key: "charts.problem.histogramOneColumn" });
  });
});

describe("heatmap and treemap in the builder", () => {
  it("know their roles: a heatmap needs both categories, a treemap's second level is optional", () => {
    expect(capabilities("heatmap")).toMatchObject({ splitRole: "columns", aggregate: true, seriesAxis: true, multiValues: false, labels: true });
    expect(capabilities("treemap")).toMatchObject({ splitRole: "level2", aggregate: true, seriesAxis: true, orientation: false });
  });
  it("fill both axes of a heatmap from the two category columns, and one box level for a treemap", () => {
    const h = newDraft("heatmap", CATS);
    expect([h.category, h.splitBy, h.values, h.aggregate]).toEqual([0, 1, [2], "sum"]);
    const t = newDraft("treemap", CATS);
    expect([t.category, t.splitBy, t.values]).toEqual([0, null, [2]]);
  });
  it("a heatmap is not ready until its columns are chosen; a treemap is", () => {
    expect(missing({ ...newDraft("heatmap", CATS), splitBy: null })).toEqual(["splitBy"]);
    expect(missing(newDraft("heatmap", CATS))).toEqual([]);
    expect(missing(newDraft("treemap", CATS))).toEqual([]);
  });
  it("writes the second dimension, its order and its Top N", () => {
    const h = { ...newDraft("heatmap", CATS), colSortBy: "value" as const, colSortDir: "desc" as const, colTopN: 5, colOther: true, labels: "value" as const };
    const spec = draftToSpec(h, { ...CTX, columns: CATS });
    expect(spec).toMatchObject({ type: "heatmap", series_by: 1, series_sort: { by: "value", direction: "desc" }, series_limit: { top_n: 5, end: "top", other: true } });
    expect(spec.series).toEqual([{ name: "sales", value_col: 2, category_col: 0, aggregate: "sum" }]);
    expect(spec.options).toMatchObject({ labels: "value" });
    const t = draftToSpec({ ...newDraft("treemap", CATS), splitBy: 1, colTopN: 3 }, { ...CTX, columns: CATS });
    expect(t).toMatchObject({ series_by: 1, series_limit: { top_n: 3 } });
    expect(draftToSpec(newDraft("treemap", CATS), { ...CTX, columns: CATS })).not.toHaveProperty("series_by");
    expect(draftToSpec({ ...newDraft("treemap", CATS), colTopN: 3 }, { ...CTX, columns: CATS })).not.toHaveProperty("series_limit"); // nothing to limit without a second level
  });
  it("round-trips through a saved chart", () => {
    const h = { ...newDraft("heatmap", CATS), colSortBy: "category" as const, colTopN: 4, sortBy: "value" as const, topN: 6 };
    expect(specToDraft(draftToSpec(h, { ...CTX, columns: CATS }, "z"), CATS)).toMatchObject({
      type: "heatmap", category: 0, splitBy: 1, colSortBy: "category", colTopN: 4, sortBy: "value", topN: 6,
    });
  });
  it("a suggestion carries the column category", () => {
    const s: ChartSuggestion = { type: "heatmap", reason: "two_categories_and_number", series: [{ name: "sales", value_col: 2, category_col: 0, aggregate: "sum" }], series_by: 1 };
    const d = draftFromSuggestion(s, CATS);
    expect([d.type, d.category, d.splitBy, d.values]).toEqual(["heatmap", 0, 1, [2]]);
  });
  it("switching between a bar chart and a heatmap starts from sensible roles", () => {
    const bar = { ...newDraft("bar", CATS), title: "T" };
    const h = switchType(bar, "heatmap", CATS, []);
    expect([h.type, h.title, h.splitBy]).toEqual(["heatmap", "T", 1]);
    expect(switchType(h, "treemap", CATS, []).splitBy).toBe(1); // the second category carries over to the second level
  });
  it("explains the refusals in plain words", () => {
    const err = (code: string, path: string) => new ApiError({ code: "validation_failed", message: "x", status: 400, details: [{ code, path, message: "m" }] });
    const heat = newDraft("heatmap", CATS);
    const tm = newDraft("treemap", CATS);
    expect(problemOf(err("invalid_param", "/series_by"), heat, CATS)).toMatchObject({ field: "splitBy", key: "charts.problem.heatmapColumns" });
    expect(problemOf(err("chart_too_many_categories", "/series/0/category_col"), heat, CATS)).toMatchObject({ key: "charts.problem.tooManyRows" });
    expect(problemOf(err("chart_too_many_series", "/series_by"), heat, CATS)).toMatchObject({ key: "charts.problem.tooManyColumns" });
    expect(problemOf(err("chart_too_many_categories", "/series/0/category_col"), tm, CATS)).toMatchObject({ key: "charts.problem.tooManyBoxes" });
    expect(problemOf(err("invalid_param", "/series/0/aggregate"), tm, CATS)).toMatchObject({ field: "aggregate", key: "charts.problem.treemapAdditive" });
    expect(problemOf(err("invalid_param", "/series/0/value_col"), tm, CATS)).toMatchObject({ field: "values", key: "charts.problem.treemapPositive" });
    expect(problemOf(err("invalid_param", "/series_limit/other"), heat, CATS)).toMatchObject({ field: "limit", key: "charts.problem.otherNeedsSum" });
  });
});

describe("waterfall in the builder", () => {
  const STEPS = [col(0, "step", { kind: "text", looks_like: "category", distinct: 5 }), col(1, "change", { looks_like: "measure", default_aggregate: "sum", min: -30, max: 100 })];
  it("needs ordered steps and one number; rows are shown as they are unless the person combines them", () => {
    expect(capabilities("waterfall")).toMatchObject({ categoryRole: "category", aggregate: true, waterfall: true, multiValues: false, limit: false });
    const d = newDraft("waterfall", STEPS);
    expect([d.category, d.values, d.aggregate, d.aggregates]).toEqual([0, [1], "none", { 1: "none" }]);
    expect(missing(newDraft("waterfall", []))).toEqual(["category", "values"]);
  });
  it("writes the final total and the marked steps only for a waterfall", () => {
    const w = { ...newDraft("waterfall", STEPS), showTotal: true, totals: ["Q1"] };
    const spec = draftToSpec(w, { ...CTX, columns: STEPS });
    expect(spec.options).toMatchObject({ show_total: true, totals: ["Q1"] });
    expect(spec.series).toEqual([{ name: "change", value_col: 1, category_col: 0 }]); // raw: no aggregate
    expect(draftToSpec({ ...w, aggregates: { 1: "sum" }, aggregate: "sum" }, { ...CTX, columns: STEPS }).series[0]!.aggregate).toBe("sum");
    expect(draftToSpec({ ...newDraft("bar", COLS), showTotal: true, totals: ["x"] }, CTX).options).not.toHaveProperty("show_total");
    expect(draftToSpec({ ...newDraft("bar", COLS), totals: ["x"] }, CTX).options).not.toHaveProperty("totals");
  });
  it("round-trips and opens with its settings", () => {
    const w = { ...newDraft("waterfall", STEPS), showTotal: true, totals: ["a", "b"], sortBy: "value" as const };
    expect(specToDraft(draftToSpec(w, { ...CTX, columns: STEPS }, "w"), STEPS)).toMatchObject({ type: "waterfall", showTotal: true, totals: ["a", "b"], sortBy: "value", aggregate: "none" });
  });
  it("moving to a waterfall from a chart that combines rows starts from showing rows as they are", () => {
    const bar = { ...newDraft("bar", COLS), title: "T" };
    const w = switchType(bar, "waterfall", COLS, []);
    expect([w.type, w.title, w.aggregate]).toEqual(["waterfall", "T", "none"]);
  });
  it("a suggestion for a waterfall carries its columns and no aggregate", () => {
    const s: ChartSuggestion = { type: "waterfall", reason: "changes_to_total", series: [{ name: "change", value_col: 1, category_col: 0 }] };
    const d = draftFromSuggestion(s, STEPS);
    expect([d.type, d.category, d.values, d.aggregate]).toEqual(["waterfall", 0, [1], "none"]);
  });
  it("explains the refusals in plain words", () => {
    const err = (code: string, path: string) => new ApiError({ code: "validation_failed", message: "x", status: 400, details: [{ code, path, message: "m" }] });
    const w = newDraft("waterfall", STEPS);
    expect(problemOf(err("invalid_param", "/series/0/aggregate"), w, STEPS)).toMatchObject({ field: "aggregate", key: "charts.problem.waterfallAggregate" });
    expect(problemOf(err("invalid_param", "/sort"), w, STEPS)).toMatchObject({ key: "charts.problem.waterfallSortTotals" });
    expect(problemOf(err("chart_too_many_categories", "/series/0/category_col"), w, STEPS)).toMatchObject({ key: "charts.problem.tooManySteps" });
  });
});

describe("calendar of a date axis", () => {
  const REAL: ChartColumnProfile[] = [col(0, "when", { kind: "date", looks_like: "time", distinct: 90 }), col(1, "v", { looks_like: "measure" })];
  it("a real date column starts in the calendar the person reads dates in; text dates keep their own", () => {
    expect(withDisplayCalendar(newDraft("line", REAL), REAL, "hijri").calendar).toBe("hijri");
    expect(withDisplayCalendar(newDraft("line", REAL), REAL, "jalali").calendar).toBe("jalali");
    expect(withDisplayCalendar(newDraft("line", DATE_COLS), DATE_COLS, "hijri").calendar).toBe("jalali"); // text written in Jalali
    const bar = newDraft("bar", COLS);
    expect(withDisplayCalendar(bar, COLS, "hijri")).toBe(bar); // no date axis: untouched
  });
  it("changing the chart type keeps the calendar and step the person chose while the axis column stays", () => {
    const d = { ...newDraft("bar", REAL), calendar: "hijri" as const, granularity: "quarter" as const };
    const line = switchType(d, "line", REAL, []);
    expect([line.calendar, line.granularity]).toEqual(["hijri", "quarter"]);
    expect([switchType(d, "area", REAL, []).calendar]).toEqual(["hijri"]);
  });
  it("Hijri is written to the spec and read back when a chart is edited", () => {
    const d = { ...withDisplayCalendar(newDraft("line", REAL), REAL, "hijri"), granularity: "quarter" as const };
    const spec = draftToSpec(d, { ...CTX, columns: REAL });
    expect(spec.time).toEqual({ calendar: "hijri", granularity: "quarter" });
    expect(specToDraft(spec, REAL)).toMatchObject({ calendar: "hijri", granularity: "quarter" });
  });
});
