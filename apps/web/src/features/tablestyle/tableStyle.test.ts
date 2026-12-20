import { describe, expect, it } from "vitest";
import { MAX_BANDS, PALETTES, planStyle, totalFormula } from "./tableStyle";

const blue = PALETTES[0]!;

describe("planStyle", () => {
  it("makes the first row the header and bands every second data row", () => {
    const p = planStyle("s", { r0: 2, c0: 1, r1: 8, c1: 4 }, blue, true, false);
    expect(p.range).toEqual({ sheet_id: "s", r0: 2, c0: 1, r1: 2, c1: 4 });
    expect(p.change).toMatchObject({ bold: true, fill_color: "#1F4E79", font_color: "#FFFFFF" });
    expect(p.extra.map((x) => x.range.r0)).toEqual([4, 6, 8]); // data rows 3..8: the 2nd, 4th, 6th
    expect(p.bandsCut).toBe(false);
  });
  it("adds a bold total row under the table, and no bands when they are off", () => {
    const p = planStyle("s", { r0: 0, c0: 0, r1: 3, c1: 1 }, blue, false, true);
    expect(p.extra).toHaveLength(1);
    expect(p.extra[0]?.range).toEqual({ sheet_id: "s", r0: 4, c0: 0, r1: 4, c1: 1 });
    expect(p.extra[0]?.change.bold).toBe(true);
  });
  it("never sends more ranges than the server takes", () => {
    const p = planStyle("s", { r0: 0, c0: 0, r1: 5000, c1: 1 }, blue, true, true);
    expect(p.extra.length).toBeLessThanOrEqual(MAX_BANDS + 1);
    expect(p.bandsCut).toBe(true);
  });
  it("keeps the header, bands and total apart (no overlaps)", () => {
    const p = planStyle("s", { r0: 0, c0: 0, r1: 9, c1: 1 }, blue, true, true);
    const rows = [p.range, ...p.extra.map((x) => x.range)].map((x) => x.r0);
    expect(new Set(rows).size).toBe(rows.length);
  });
});

describe("totalFormula", () => {
  it("uses SUBTOTAL so that filtered-out rows are left out", () => {
    expect(totalFormula("sum", "D", 4, 50)).toBe("=SUBTOTAL(109,D4:D50)");
    expect(totalFormula("average", "B", 2, 9)).toBe("=SUBTOTAL(101,B2:B9)");
  });
});
