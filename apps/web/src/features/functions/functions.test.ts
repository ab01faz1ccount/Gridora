import { describe, expect, it } from "vitest";
import { buildFormula } from "./build";
import { FUNCTIONS, functionById, searchFunctions } from "./catalog";

const fn = (id: string) => {
  const f = functionById(id);
  if (!f) throw new Error(id);
  return f;
};

describe("buildFormula", () => {
  it("builds from plain fields, uppercasing refs and accepting Persian digits", () => {
    expect(buildFormula(fn("SUM"), ["a۱:a۵"]).formula).toBe("=SUM(A1:A5)");
  });
  it("quotes text criteria but keeps numbers and refs", () => {
    const f = fn("COUNTIF");
    expect(buildFormula(f, ["B1:B5", "سیب"]).formula).toBe('=COUNTIF(B1:B5,"سیب")');
    expect(buildFormula(f, ["B1:B5", "3"]).formula).toBe("=COUNTIF(B1:B5,3)");
    expect(buildFormula(f, ["B1:B5", "d1"]).formula).toBe("=COUNTIF(B1:B5,D1)");
  });
  it("reports missing required fields", () => {
    const r = buildFormula(fn("SUM"), [""]);
    expect(r.formula).toBeNull();
    expect(r.errors[0]).toBe("required");
  });
  it("rejects a bad range", () => {
    expect(buildFormula(fn("SUM"), ["سلام"]).errors[0]).toBe("bad");
  });
});

describe("text and date functions", () => {
  it("passes a choice value through unchanged", () => {
    expect(buildFormula(fn("DATEDIF"), ["A1", "B1", '"Y"']).formula).toBe('=DATEDIF(A1,B1,"Y")');
  });
  it("quotes text arguments", () => {
    expect(buildFormula(fn("SUBSTITUTE"), ["A1", "-", "/"]).formula).toBe('=SUBSTITUTE(A1,"-","/")');
  });
  it("is found by Persian words", () => {
    expect(searchFunctions("سن").some((f) => f.id === "DATEDIF")).toBe(true);
    expect(searchFunctions("پیدا کردن").some((f) => f.id === "FIND")).toBe(true);
  });
});

describe("searchFunctions", () => {
  it("finds by Persian name and by English id", () => {
    expect(searchFunctions("میانگین").some((f) => f.id === "AVERAGE")).toBe(true);
    expect(searchFunctions("sumif")[0]?.id).toMatch(/^SUMIF/);
  });
  it("has unique ids", () => {
    expect(new Set(FUNCTIONS.map((f) => f.id)).size).toBe(FUNCTIONS.length);
  });
});
