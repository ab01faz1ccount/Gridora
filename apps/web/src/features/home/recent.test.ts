import type { FileRecord } from "@contracts";
import { describe, expect, it } from "vitest";
import { lineages } from "./recent";

const F = (id: string, at: string, over: Partial<FileRecord> = {}): FileRecord => ({
  id, workspace_id: "w", owner_id: "u", kind: "workbook", display_name: id, size_bytes: 1, sha256: "", created_at: at, ...over,
});

describe("lineages", () => {
  it("an upload and the versions saved from it are one card, showing the newest", () => {
    const out = lineages([
      F("a", "2026-01-01", { kind: "original" }), F("b", "2026-01-02", { parent_id: "a" }), F("c", "2026-01-03", { parent_id: "b" }),
      F("x", "2026-01-05"),
    ]);
    expect(out.map((r) => [r.file.id, r.versions])).toEqual([["x", 1], ["c", 3]]);
  });
  it("ignores tables and exports, and orders by recency", () => {
    const out = lineages([F("e", "2026-02-01", { kind: "export" }), F("t", "2026-02-02", { kind: "table" }), F("o", "2026-01-01"), F("n", "2026-01-09")]);
    expect(out.map((r) => r.file.id)).toEqual(["n", "o"]);
  });
  it("a missing parent does not break grouping", () => {
    expect(lineages([F("k", "2026-01-01", { parent_id: "gone" })]).map((r) => r.file.id)).toEqual(["k"]);
  });
});
