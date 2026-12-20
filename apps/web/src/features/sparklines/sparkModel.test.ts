import { describe, expect, it } from "vitest";
import { draw } from "./sparkModel";

describe("sparkline drawing", () => {
  it("draws a line from the lowest to the highest value", () => {
    const d = draw("line", [1, 2, 3], 63, 23, false);
    expect(d.path).toBe("M3.0 20.0L31.5 11.5L60.0 3.0");
    expect(d.dot).toEqual({ x: 60, y: 3 });
  });
  it("runs right to left in a right-to-left sheet", () => {
    expect(draw("line", [1, 3], 63, 23, true).path).toBe("M60.0 20.0L3.0 3.0");
  });
  it("leaves a gap where a cell is empty", () => {
    expect(draw("line", [1, null, 3], 63, 23, false).path).toBe("M3.0 20.0M60.0 3.0");
  });
  it("draws one bar per number, negative ones below the zero line", () => {
    const d = draw("column", [2, -2, 0], 63, 23, false);
    expect(d.marks).toHaveLength(3);
    expect(d.marks[0]?.neg).toBe(false);
    expect(d.marks[1]?.neg).toBe(true);
    expect(d.marks[1]?.y).toBeGreaterThan((d.marks[0]?.y ?? 0) + (d.marks[0]?.h ?? 0) - 0.01);
  });
  it("draws win/loss as up and down ticks and skips zeros", () => {
    const d = draw("winloss", [5, -1, 0, 2], 63, 23, false);
    expect(d.marks.map((m) => m.neg)).toEqual([false, true, false]);
  });
  it("draws nothing when there is no number or no room", () => {
    expect(draw("line", [null, null], 63, 23, false).path).toBeNull();
    expect(draw("column", [1], 4, 4, false).marks).toEqual([]);
  });
});
