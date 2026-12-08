import type { Validation } from "@contracts";
import { describe, expect, it } from "vitest";
import { allowed, listRuleAt, refusal, sourceRect } from "./rules";

const rng = (r0: number, c0: number, r1: number, c1: number) => ({ sheet_id: "s1", r0, c0, r1, c1 });
const list: Validation = { kind: "list", items: ["a", "b"], ranges: [rng(1, 1, 4, 1), rng(8, 3, 8, 3)], allow_blank: true };

describe("validation rules", () => {
  it("finds the list rule that covers a cell and ignores other kinds", () => {
    const whole: Validation = { kind: "whole", ranges: [rng(0, 0, 9, 9)] };
    expect(listRuleAt([whole, list], 2, 1)).toBe(list);
    expect(listRuleAt([whole, list], 8, 3)).toBe(list);
    expect(listRuleAt([whole, list], 2, 2)).toBeUndefined();
    expect(listRuleAt(undefined, 0, 0)).toBeUndefined();
  });
  it("reads a list source on the same sheet", () => {
    expect(sourceRect("$D$1:$D$9")).toEqual({ r0: 0, c0: 3, r1: 8, c1: 3 });
    expect(sourceRect("=B2")).toEqual({ r0: 1, c0: 1, r1: 1, c1: 1 });
    expect(sourceRect("AA3:AB4")).toEqual({ r0: 2, c0: 26, r1: 3, c1: 27 });
    expect(sourceRect("Names")).toBeNull();
    expect(sourceRect("Sheet2!A1:A3")).toBeNull();
  });
  it("allows what the list holds, blanks as the rule says, and anything when the list is unknown", () => {
    expect(allowed(list, ["a", "b"], "a")).toBe(true);
    expect(allowed(list, ["a", "b"], " b ")).toBe(true);
    expect(allowed(list, ["a", "b"], "c")).toBe(false);
    expect(allowed(list, ["a", "b"], "")).toBe(true);
    expect(allowed({ ...list, allow_blank: false }, ["a"], "  ")).toBe(false);
    expect(allowed(list, null, "zzz")).toBe(true);
  });
  it("uses the file's own message when there is one", () => {
    expect(refusal({ ...list, error: "Pick one" }, "default")).toBe("Pick one");
    expect(refusal(list, "default")).toBe("default");
  });
});
