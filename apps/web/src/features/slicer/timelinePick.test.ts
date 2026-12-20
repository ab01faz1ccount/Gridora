import { describe, expect, it } from "vitest";
import type { FilterEntry } from "@/features/workbook/FilterMenu";
import { afterPeriodClick, chosenPeriods, periodsOf } from "./timelinePick";

const d = (iso: string, count = 1, selected = true): FilterEntry => ({ key: `d:${iso}`, label: iso, kind: "date", count, selected });
// 2025-03-21 = 1 Farvardin 1404; 2025-05-22 = 1 Khordad 1404; 2025-06-22 = 1 Tir 1404
const entries = [d("2025-03-25", 2), d("2025-03-30"), d("2025-06-25", 3), { key: "s:x", label: "x", kind: "str", count: 1, selected: true }];

describe("timeline periods", () => {
  it("groups dates by Jalali month and fills the gap", () => {
    const p = periodsOf(entries, "month");
    expect(p.map((x) => x.id)).toEqual([140401, 140402, 140403, 140404]);
    expect(p[0]!.count).toBe(3);
    expect(p[1]!.count).toBe(0);
    expect(p[3]!.count).toBe(3);
  });
  it("year level has one period", () => {
    const p = periodsOf(entries, "year");
    expect(p.length).toBe(1);
    expect(p[0]!.count).toBe(6);
  });
  it("click, ctrl-click and shift-click", () => {
    const p = periodsOf(entries, "month");
    const one = afterPeriodClick(p, entries, new Set(), 140401, "one", null, false);
    expect([...one.ids]).toEqual([140401]);
    expect(one.crit?.keys.map((k) => k[0])).toEqual(["d:2025-03-25", "d:2025-03-30"]);
    const range = afterPeriodClick(p, entries, one.ids, 140404, "range", 140401, false);
    expect(range.ids.size).toBe(4);
    const off = afterPeriodClick(p, entries, one.ids, 140401, "one", null, false);
    expect(off.crit).toBeNull();
    const tog = afterPeriodClick(p, entries, one.ids, 140404, "toggle", null, false);
    expect(tog.ids.size).toBe(2);
  });
  it("knows which periods the filter has chosen", () => {
    const p = periodsOf(entries, "month");
    const filtered = entries.map((e) => ({ ...e, selected: e.label.startsWith("2025-03") }));
    expect([...chosenPeriods(p, filtered)]).toEqual([140401]);
    expect(chosenPeriods(p, entries).size).toBe(0);
  });
});
