import { describe, expect, it } from "vitest";
import { complete, enclosingCall, makeAssist, suggestIds, wordAt } from "./autocomplete";

describe("autocomplete", () => {
  it("only helps inside formulas and outside quoted text", () => {
    expect(wordAt("SUM", 3)).toBeNull();
    expect(wordAt('="su', 4)).toBeNull();
    expect(wordAt("=SU", 3)).toEqual({ word: "SU", start: 1 });
    expect(wordAt("=A1+SU", 6)).toEqual({ word: "SU", start: 4 });
    expect(wordAt("=Sheet2!SU", 10)).toBeNull();
  });
  it("suggests names that start with the typed letters first", () => {
    const ids = suggestIds("sumi");
    expect(ids[0]).toBe("SUMIF");
    expect(suggestIds("AVERAGE")[0]).toBe("AVERAGE");
  });
  it("completes with an opening bracket once", () => {
    expect(complete("=SU", 3, "SUM")).toEqual({ text: "=SUM(", caret: 5 });
    expect(complete("=SU(1)", 3, "SUM")).toEqual({ text: "=SUM(1)", caret: 5 });
  });
  it("finds the call and the argument being typed", () => {
    expect(enclosingCall("=SUM(A1,", 8)).toEqual({ name: "SUM", index: 1 });
    expect(enclosingCall('=IF(A1>1,"a,b",SUM(B1:B2,', 25)).toEqual({ name: "SUM", index: 1 });
    expect(enclosingCall("=(1+2)", 5)).toBeNull();
    expect(enclosingCall("=SUM(1)+", 8)).toBeNull();
  });
  it("hints the current argument in the user's language", () => {
    const a = makeAssist("fa");
    const h = a.hint("=COUNTIF(A1:A5,", 15);
    expect(h?.active).toBe("شرط");
    expect(h?.before.startsWith("COUNTIF(")).toBe(true);
    expect(makeAssist("en").hint("=COUNTIF(", 9)?.active).toBe("Range");
    expect(a.hint("=COUNTIF(A1,1,2,", 16)).toBeNull();
  });
});
