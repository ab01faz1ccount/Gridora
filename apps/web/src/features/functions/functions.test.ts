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

describe("conditions and values", () => {
  it("builds a condition from plain words", () => {
    expect(buildFormula(fn("IF"), ["a3>25", "بالا", "پایین"]).formula).toBe('=IF(A3>25,"بالا","پایین")');
    expect(buildFormula(fn("IF"), ["B1=سیب", "1", ""]).formula).toBe('=IF(B1="سیب",1)');
    expect(buildFormula(fn("IF"), ["A1≥۱۰", "A2", "0"]).formula).toBe("=IF(A1>=10,A2,0)");
  });
  it("refuses something that is not a comparison", () => {
    expect(buildFormula(fn("IF"), ["سلام", "1", "2"]).errors[0]).toBe("bad");
  });
  it("takes percentages and several values", () => {
    expect(buildFormula(fn("PMT"), ["۱٪", "12", "1000000"]).formula).toBe("=PMT(1%,12,1000000)");
    expect(buildFormula(fn("CHOOSE"), ["2", "الف, ب, ج"]).formula).toBe('=CHOOSE(2,"الف","ب","ج")');
  });
});

describe("arrays and more", () => {
  it("filters with a range condition", () => {
    expect(buildFormula(fn("FILTER"), ["A1:A5", "a1:a5>20", ""]).formula).toBe("=FILTER(A1:A5,A1:A5>20)");
  });
  it("finds spilling functions by what people say", () => {
    const u = searchFunctions("حذف تکراری")[0];
    expect(u?.id).toBe("UNIQUE");
    expect(u?.spill).toBe(true);
    expect(searchFunctions("شمسی").some((f) => f.id === "JYEAR")).toBe(true);
  });
  it("keeps the quoted unit in a choice", () => {
    expect(buildFormula(fn("CONVERT"), ["5", '"km"', '"mi"']).formula).toBe('=CONVERT(5,"km","mi")');
  });
});

describe("old names, manual functions and databases", () => {
  it("lists old names only through search and ranks them below the new one", () => {
    const listed = FUNCTIONS.filter((f) => !f.legacy);
    expect(listed.some((f) => f.id === "TDIST")).toBe(false);
    const hits = searchFunctions("t توزیع").map((f) => f.id);
    expect(hits.indexOf("T.DIST.2T")).toBeLessThan(hits.indexOf("TDIST") === -1 ? 99 : hits.indexOf("TDIST"));
    expect(searchFunctions("TDIST")[0]?.legacy).toBe("T.DIST.2T");
  });
  it("marks LET and LAMBDA as manual and every old name points to a real function", () => {
    expect(functionById("LET")?.manual).toBe(true);
    for (const f of FUNCTIONS) if (f.legacy) expect(functionById(f.legacy)).toBeDefined();
  });
  it("builds a database function with a quoted column name or a number", () => {
    expect(buildFormula(fn("DSUM"), ["j1:l6", "قیمت", "n1:n2"]).formula).toBe('=DSUM(J1:L6,"قیمت",N1:N2)');
    expect(buildFormula(fn("DSUM"), ["J1:L6", "2", "N1:N2"]).formula).toBe("=DSUM(J1:L6,2,N1:N2)");
  });
  it("passes a recipe choice through as is", () => {
    expect(buildFormula(fn("MAP"), ["A1:A5", "LAMBDA(x,x*2)"]).formula).toBe("=MAP(A1:A5,LAMBDA(x,x*2))");
  });
});
