import type { ExcelChart, ExcelPivot } from "@contracts";
import { describe, expect, it } from "vitest";
import { convertedSpec, drawable, frameOf, viewOf } from "./excelChart";
import { parseSpan, rebuild } from "./pivot";

const chart: ExcelChart = {
  id: "xl/charts/chart1.xml", sheet_id: "s1", name: "Chart 1", title: "Sales", type: "bar", horizontal: false, stack: "none", donut: false,
  legend: true, axis_titles: { x: "Month" }, anchor: { r0: 1, c0: 4, dx0: 2, dy0: 3, r1: 10, c1: 8, dx1: 0, dy1: 0 },
  series: [{ name: "Sales", categories: ["Jan", "Feb"], values: [10, 20], refs: [] }, { name: "Cost", categories: ["Jan", "Feb"], values: [4, 5], refs: [] }],
  source: { range: { sheet_id: "s1", r0: 0, c0: 0, r1: 2, c1: 2 }, category_col: 0, value_cols: [1, 2] }, warnings: [],
};
const locate = (r: number, c: number) => ({ top: r * 20, start: c * 64 });

describe("Excel charts on the sheet", () => {
  it("is placed from its anchor cells and offsets", () => {
    expect(frameOf(chart.anchor, locate)).toEqual({ top: 23, start: 258, w: 254, h: 177 });
    expect(frameOf({ r0: 0, c0: 0, dx0: 0, dy0: 0, dx1: 0, dy1: 0, w: 500, h: 300 }, locate)).toMatchObject({ w: 500, h: 300 });
  });
  it("is drawn with the cells' values and its own title and legend", () => {
    const v = viewOf(chart);
    expect(v.data.categories).toEqual(["Jan", "Feb"]);
    expect(v.data.series).toEqual([{ name: "Sales", values: [10, 20] }, { name: "Cost", values: [4, 5] }]);
    expect(v.spec.title).toBe("Sales");
    expect(v.spec.options.axis_titles).toEqual({ x: "Month" });
    expect(drawable({ ...chart, type: "other" })).toBe(false);
  });
  it("becomes one of our charts on the same table, at the same place", () => {
    const place = { sheet_id: "s1", r: 1, c: 4, dx: 2, dy: 3, w: 254, h: 177 };
    const s = convertedSpec(chart, "wb", place);
    expect(s?.series.map((x) => [x.value_col, x.category_col])).toEqual([[1, 0], [2, 0]]);
    expect(s?.source).toEqual({ kind: "sheet_range", range: chart.source?.range });
    expect(s?.placement).toEqual(place);
    expect(s?.origin).toBe(chart.id);
    expect(convertedSpec({ ...chart, source: null }, "wb", place)).toBeNull();
  });
});

const pivot: ExcelPivot = {
  id: "p", sheet_id: "s1", name: "PivotSales", location: { sheet_id: "s1", r0: 2, c0: 7, r1: 5, c1: 8 }, source_sheet: "Sheet1", source_ref: "A1:C4",
  rows: ["City"], cols: ["Year"], filters: [], values: [{ field: "Sales", func: "average", name: "Avg" }], values_on: "cols", warnings: [],
};

describe("Excel pivot tables", () => {
  it("reads a source address", () => {
    expect(parseSpan("$A$1:C4")).toEqual({ r0: 0, c0: 0, r1: 3, c1: 2 });
    expect(parseSpan("Table1")).toBeNull();
  });
  it("is rebuilt with our pivot operation from its own source", () => {
    const r = rebuild(pivot, "sheet1");
    expect(r).toMatchObject({ ok: true, notes: [], seed: { type: "pivot", range: { r0: 0, c0: 0, r1: 3, c1: 2 }, params: { index: ["City"], columns: "Year", values: "Sales", fn: "avg" } } });
  });
  it("says why it cannot be rebuilt", () => {
    expect(rebuild(pivot, "Other")).toEqual({ ok: false, why: "otherSheet" });
    expect(rebuild({ ...pivot, cols: [] }, "Sheet1")).toEqual({ ok: false, why: "noColumns" });
    expect(rebuild({ ...pivot, source_ref: null, source_name: "T" }, "Sheet1")).toEqual({ ok: false, why: "noSource" });
  });
  it("tells what is left out", () => {
    const r = rebuild({ ...pivot, cols: ["a", "b"], values: [...pivot.values, pivot.values[0]!], filters: ["f"] }, "Sheet1");
    expect(r.ok && r.notes).toEqual(["manyColumns", "manyValues", "filters"]);
  });
});
