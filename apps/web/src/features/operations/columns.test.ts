import type { Cell } from "@contracts";
import { describe, expect, it } from "vitest";
import { tableColumns, tableTop } from "./columns";

const grid = (rows: (string | null)[][]) => (r: number, c: number): Cell | undefined => {
  const s = rows[r]?.[c];
  return s ? { r, c, v: { k: "str", s } } : undefined;
};

describe("tableTop", () => {
  it("skips a title and a blank row above the table", () => {
    const g = grid([["Staff list", null, null], [null, null, null], ["Name", "Salary", "City"], ["Ali", "5", "Rasht"]]);
    expect(tableTop(g, 4, 3)).toBe(2);
  });
  it("leaves a table that starts on the first row alone", () => {
    expect(tableTop(grid([["Name", "Salary"], ["Ali", "5"]]), 2, 2)).toBe(0);
  });
  it("leaves a one-column sheet alone", () => {
    expect(tableTop(grid([["a"], ["b"]]), 2, 1)).toBe(0);
  });
});

describe("tableColumns", () => {
  it("widens a picked column to the whole header row of its table", () => {
    const g = grid([["Name", "Salary", "City", null, "Other"]]);
    expect(tableColumns(g, 0, 1, 1, 5)).toEqual({ c0: 0, c1: 2 });
    expect(tableColumns(g, 0, 4, 4, 5)).toEqual({ c0: 4, c1: 4 });
  });
});
