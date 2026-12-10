import type { ChartColumnProfile } from "@contracts";
import { describe, expect, it } from "vitest";
import { applyOverrides, hintFor } from "./statModel";

const col = (extra: Partial<ChartColumnProfile>): ChartColumnProfile => ({ index: 0, name: "c", kind: "number", nulls: 0, distinct: 50, ...extra });

describe("applyOverrides", () => {
  it("leaves the columns alone without a choice", () => {
    const cols = [col({ looks_like: "measure" })];
    expect(applyOverrides(cols, {})).toBe(cols);
  });
  it("one choice re-roles the column: a number treated as categories, an ID treated as a measure", () => {
    const year = applyOverrides([col({ stat_type: "discrete", looks_like: "measure", default_aggregate: "sum" })], { 0: "ordinal" })[0]!;
    expect([year.stat_type, year.looks_like, year.default_aggregate]).toEqual(["ordinal", "category", null]);
    const id = applyOverrides([col({ stat_type: "identifier", looks_like: "identifier", default_aggregate: "count" })], { 0: "continuous" })[0]!;
    expect([id.looks_like, id.default_aggregate]).toEqual(["measure", "sum"]);
  });
});

describe("hintFor", () => {
  it("warns about a continuous axis, a text or ID value, and stays quiet when counting", () => {
    expect(hintFor("axis", col({ stat_type: "continuous" }), false)).toBe("continuousAxis");
    expect(hintFor("axis", col({ stat_type: "nominal", kind: "text" }), false)).toBeNull();
    expect(hintFor("value", col({ stat_type: "nominal", kind: "text" }), false)).toBe("textValues");
    expect(hintFor("value", col({ stat_type: "identifier" }), false)).toBe("identifierValues");
    expect(hintFor("value", col({ stat_type: "identifier" }), true)).toBeNull();
    expect(hintFor("value", col({ stat_type: "continuous" }), false)).toBeNull();
  });
});
