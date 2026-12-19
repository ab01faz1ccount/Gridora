import { describe, expect, it } from "vitest";
import { autoFormulas, occupiedTarget } from "./autoSum";

// A: names, B: numbers.  Row 1 is the header.
const grid: Record<string, string> = { "0,0": "نام", "0,1": "تعداد", "1,0": "خیار", "1,1": "10", "2,0": "گوجه", "2,1": "20" };
const raw = (r: number, c: number) => grid[`${r},${c}`] ?? "";

describe("autoFormulas", () => {
  it("puts the total under the selected numbers", () => {
    expect(autoFormulas({ r0: 1, r1: 2, c0: 1, c1: 1 }, "SUM", raw, 3)).toEqual([{ r: 3, c: 1, text: "=SUM(B2:B3)" }]);
  });
  it("totals every numeric column and skips text columns", () => {
    const edits = autoFormulas({ r0: 1, r1: 2, c0: 0, c1: 1 }, "AVERAGE", raw, 3);
    expect(edits).toEqual([{ r: 3, c: 1, text: "=AVERAGE(B2:B3)" }]);
  });
  it("on the empty cell under a column sums the numbers right above it", () => {
    expect(autoFormulas({ r0: 3, r1: 3, c0: 1, c1: 1 }, "SUM", raw, 3)).toEqual([{ r: 3, c: 1, text: "=SUM(B2:B3)" }]);
  });
  it("does nothing when there is nothing numeric", () => {
    expect(autoFormulas({ r0: 1, r1: 1, c0: 0, c1: 0 }, "SUM", raw, 3)).toEqual([]);
  });
});

describe("occupiedTarget", () => {
  const sel = { r0: 1, r1: 2, c0: 1, c1: 1 };
  it("finds a result cell that would overwrite existing data", () => {
    const filled = (r: number, c: number) => (r === 3 && c === 1 ? "999" : raw(r, c));
    const edits = autoFormulas(sel, "SUM", filled, 5);
    expect(occupiedTarget(edits, sel, filled)).toEqual(edits[0]);
  });
  it("is fine when the cell under the selection is empty", () => {
    expect(occupiedTarget(autoFormulas(sel, "SUM", raw, 5), sel, raw)).toBeUndefined();
  });
  it("ignores a single selected cell: the person picked it on purpose", () => {
    const one = { r0: 3, r1: 3, c0: 1, c1: 1 };
    const filled = (r: number, c: number) => (r === 3 && c === 1 ? "999" : raw(r, c));
    expect(occupiedTarget(autoFormulas(one, "SUM", filled, 5), one, filled)).toBeUndefined();
  });
});
