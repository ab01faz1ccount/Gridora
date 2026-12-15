// An Excel chart of the opened file, made drawable by our own chart view, and the editable chart of ours it can become.
import { SCHEMA_VERSION, type ChartData, type ChartPlacement, type ChartSpec, type ExcelChart } from "@contracts";

export type Locate = (r: number, c: number) => { top: number; start: number };
export const DEFAULT_SIZE = { w: 480, h: 300 };

/** Where the chart sits and how big it is, in the pixels of the grid layer. */
export function frameOf(a: ExcelChart["anchor"], locate: Locate): { top: number; start: number; w: number; h: number } {
  const p = locate(a.r0, a.c0);
  const top = p.top + a.dy0, start = p.start + a.dx0;
  if (a.r1 != null && a.c1 != null) {
    const q = locate(a.r1, a.c1);
    return { top, start, w: Math.max(80, q.start + a.dx1 - start), h: Math.max(60, q.top + a.dy1 - top) };
  }
  return { top, start, w: Math.max(80, a.w ?? DEFAULT_SIZE.w), h: Math.max(60, a.h ?? DEFAULT_SIZE.h) };
}

export const drawable = (c: ExcelChart): boolean => c.type !== "other" && c.series.length > 0;

/** What `ChartView` needs to draw the chart as the file describes it (values read from the cells). */
export function viewOf(c: ExcelChart): { spec: ChartSpec; data: ChartData } {
  const first = c.series[0];
  const scatter = c.type === "scatter";
  const n = Math.max(0, ...c.series.map((s) => s.values.length));
  const cats = scatter
    ? (first?.x_values ?? []).map((v) => v ?? Number.NaN)
    : first && first.categories.length > 0 ? first.categories.map((v) => v ?? "") : Array.from({ length: n }, (_, i) => String(i + 1));
  const spec: ChartSpec = {
    schema_version: SCHEMA_VERSION, document_id: "", type: c.type === "other" ? "bar" : c.type, ...(c.title ? { title: c.title } : {}),
    source: { kind: "sheet_range", range: c.source?.range ?? { sheet_id: c.sheet_id, r0: 0, c0: 0, r1: 0, c1: 0 } },
    series: c.series.map((_, i) => ({ value_col: i })),
    options: { stacked: false, legend: c.legend, axis_titles: c.axis_titles, stack: c.stack, orientation: c.horizontal ? "horizontal" : "vertical", labels: "none", nulls: "gap", donut: c.donut, outliers: true, show_total: false, totals: [] },
  };
  return { spec, data: { categories: cats, series: c.series.map((s, i) => ({ name: s.name ?? String(i + 1), values: s.values })), notes: [] } };
}

/** The editable chart of ours made from an Excel chart: the same table, the same columns, drawn where the Excel chart is. */
export function convertedSpec(c: ExcelChart, workbookId: string, place: ChartPlacement): ChartSpec | null {
  const s = c.source;
  if (!s || !drawable(c)) return null;
  const { spec } = viewOf(c);
  return {
    ...spec, document_id: workbookId, source: { kind: "sheet_range", range: s.range },
    series: s.value_cols.map((v, i) => ({ name: c.series[i]?.name ?? undefined, value_col: v, ...(s.category_col != null ? { category_col: s.category_col } : {}) })),
    placement: place, origin: c.id,
  };
}
