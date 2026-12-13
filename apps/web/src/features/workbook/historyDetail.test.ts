import type { HistoryEntry } from "@contracts";
import { describe, expect, it } from "vitest";
import { describeEntry } from "./historyDetail";

const words = { empty: "(empty)", yes: "yes", no: "no" };
const entry = (delta: unknown): HistoryEntry =>
  ({ id: "1", document_id: "d", seq: 1, operation: { type: "x", params: {} }, delta, label: "x", created_at: "", undone: false }) as HistoryEntry;

describe("what a history step changed", () => {
  it("lists each changed cell with its value before and after, formulas as typed", () => {
    const d = describeEntry(entry({
      kind: "cell_patch", sheet_id: "s",
      before: [{ r: 0, c: 1, v: { k: "num", n: 5 } }, { r: 2, c: 0, v: { k: "str", s: "a" } }],
      after: [{ r: 0, c: 1, v: { k: "num", n: 9 }, f: "A1*3" }, { r: 2, c: 0, v: { k: "str", s: "a" } }, { r: 3, c: 0, v: { k: "bool", b: true } }],
    }), words);
    expect(d.lines).toEqual([
      { kind: "cell", ref: "B1", before: "5", after: "=A1*3" },
      { kind: "cell", ref: "A4", before: "(empty)", after: "yes" },
    ]);
    expect(d.more).toBe(0);
  });
  it("lists at most a dozen cells and counts the rest", () => {
    const after = Array.from({ length: 30 }, (_, i) => ({ r: i, c: 0, v: { k: "num", n: i + 1 } }));
    const d = describeEntry(entry({ kind: "cell_patch", sheet_id: "s", before: [], after }), words);
    expect(d.lines).toHaveLength(12);
    expect(d.more).toBe(18);
  });
  it("names merges, moved rows and columns, and drop-down rules", () => {
    expect(describeEntry(entry({ kind: "cell_patch", sheet_id: "s", before: [], after: [], merges_added: [[0, 0, 1, 2]] }), words).lines)
      .toEqual([{ kind: "text", key: "history.detail.mergeAdded", params: { range: "A1:C2" } }]);
    expect(describeEntry(entry({ kind: "sheet_structure", sheet_id: "s", change: { type: "axis_shift", axis: "col", op: "delete", at: 2, count: 1 } }), words).lines)
      .toEqual([{ kind: "text", key: "history.detail.deletedCols", params: { count: 1, at: "C" } }]);
    const v = describeEntry(entry({ kind: "sheet_meta", sheet_id: "s", what: "validations", before: [], after: [{ ranges: [], kind: "list", items: ["m", "f"] }] }), words).lines;
    expect(v[1]).toEqual({ kind: "text", key: "history.detail.rulesAfter", params: { count: 1, items: "m، f" } });
  });
});
