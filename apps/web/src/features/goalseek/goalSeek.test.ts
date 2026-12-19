import { describe, expect, it } from "vitest";
import { parseAddr } from "./GoalSeekPanel";

describe("parseAddr", () => {
  it("reads a cell address, in any case and with Persian digits", () => {
    expect(parseAddr("B5")).toEqual({ r: 4, c: 1 });
    expect(parseAddr(" aa12 ")).toEqual({ r: 11, c: 26 });
    expect(parseAddr("C۳")).toEqual({ r: 2, c: 2 });
  });
  it("refuses what is not one cell", () => {
    for (const bad of ["", "5", "B", "B0", "B2:C3", "=B2", "1B"]) expect(parseAddr(bad), bad).toBeNull();
  });
});
