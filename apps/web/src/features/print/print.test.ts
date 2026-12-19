import { describe, expect, it } from "vitest";
import type { Cell } from "@contracts";
import { DEFAULT_SETUP, mmToPx, pageRule, planPage, PAPER_MM } from "./pageSetup";
import { buildSheetHtml, columnWidths, type PrintData } from "./sheetHtml";

const DISPLAY = { digits: "latin", calendar: "gregorian", locale: "en", trueText: "TRUE", falseText: "FALSE" } as const;

function data(over: Partial<PrintData> = {}, texts: string[][] = [["Name", "Age"], ["Ali", "30"]]): PrintData {
  const cells = new Map<string, Cell>();
  texts.forEach((row, r) => row.forEach((s, c) => cells.set(`${r}:${c}`, { r, c, v: { k: "str", s } })));
  return { r0: 0, c0: 0, rows: texts.length, cols: texts[0]!.length, cells, styles: new Map(), rtl: false, title: "T", ...over };
}

describe("planPage", () => {
  it("keeps a narrow sheet at full size, portrait", () => {
    const p = planPage(DEFAULT_SETUP, 400, 300);
    expect(p).toMatchObject({ orientation: "portrait", scale: 1 });
  });
  it("turns a wide sheet to landscape and shrinks it to the paper width, never cut off", () => {
    const wide = mmToPx(PAPER_MM.A4[1] - 24) - 10; // fits landscape only
    const p = planPage(DEFAULT_SETUP, wide, 300);
    expect(p.orientation).toBe("landscape");
    expect(p.scale).toBe(1);
    const wider = 2000;
    const q = planPage(DEFAULT_SETUP, wider, 300);
    expect(q.scale * wider).toBeLessThanOrEqual(q.areaW + 0.5);
  });
  it("obeys a chosen direction and a custom size", () => {
    expect(planPage({ ...DEFAULT_SETUP, orientation: "portrait" }, 2000, 300).orientation).toBe("portrait");
    expect(planPage({ ...DEFAULT_SETUP, fit: "none", scalePct: 50 }, 2000, 300).scale).toBe(0.5);
  });
  it("fits the whole thing on one page when asked", () => {
    const p = planPage({ ...DEFAULT_SETUP, fit: "page", orientation: "portrait" }, 500, 5000);
    expect(p.scale * 5000).toBeLessThanOrEqual(p.areaH + 0.5);
  });
});

describe("buildSheetHtml", () => {
  it("writes a table with the paper rule, the first row repeated as a header", () => {
    const { html } = buildSheetHtml(data(), DEFAULT_SETUP, DISPLAY);
    expect(html).toContain("@page { size: A4");
    expect(html).toMatch(/<thead><tr[^>]*><td[^>]*>Name<\/td>/);
    expect(html).toContain("<td");
    expect(html).toContain("Ali");
  });
  it("escapes cell text and keeps the sheet direction", () => {
    const { html } = buildSheetHtml(data({ rtl: true }, [["<b>&"]]), DEFAULT_SETUP, DISPLAY);
    expect(html).toContain("&lt;b&gt;&amp;");
    expect(html).toContain('dir="rtl"');
  });
  it("leaves out hidden rows and sizes columns to their text", () => {
    const d = data({ hiddenRows: new Set([1]) });
    expect(buildSheetHtml(d, DEFAULT_SETUP, DISPLAY).html).not.toContain("Ali");
    const long = data({}, [["a very long heading indeed", "x"]]);
    const w = columnWidths(long, DISPLAY);
    expect(w[0]!).toBeGreaterThan(w[1]!);
  });
});

describe("header, footer and page numbers", () => {
  const plan = planPage(DEFAULT_SETUP, 400, 300);
  it("adds nothing by default", () => {
    expect(pageRule(DEFAULT_SETUP, plan)).toBe("@page { size: A4 portrait; margin: 12mm;  }");
  });
  it("puts the header at the top and page numbers at the bottom, in the chosen digits", () => {
    const rule = pageRule({ ...DEFAULT_SETUP, headerText: "Monthly report", pageNumbers: true }, plan, "persian", "صفحهٔ", "از");
    expect(rule).toContain('@top-center { content: "Monthly report"');
    expect(rule).toContain('@bottom-center { content: "صفحهٔ " counter(page, persian) " از " counter(pages, persian)');
  });
  it("keeps a footer text and the page number apart, and a hostile text cannot leave its quotes", () => {
    const rule = pageRule({ ...DEFAULT_SETUP, footerText: 'a" } body { x: y\\', pageNumbers: true }, plan);
    expect(rule).toContain("@bottom-right");
    expect(rule).toContain('"a\\" } body { x: y\\\\"');
  });
});
