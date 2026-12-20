import { describe, expect, it } from "vitest";
import type { FilterEntry } from "@/features/workbook/FilterMenu";
import { afterClick } from "./slicerPick";

const e = (key: string, selected = true): FilterEntry => ({ key, label: key, kind: "s", count: 1, selected });
const ENTRIES = [e("a"), e("b"), e("c")];
const keys = (c: ReturnType<typeof afterClick>) => c?.keys.map((k) => k[0]);

describe("afterClick", () => {
  it("shows only the clicked value when everything was shown", () => {
    expect(keys(afterClick(ENTRIES, new Set(["a", "b", "c"]), "b", false, false))).toEqual(["b"]);
  });
  it("clicking the only chosen value goes back to everything", () => {
    expect(afterClick(ENTRIES, new Set(["b"]), "b", false, false)).toBeNull();
  });
  it("clicking another value switches to it", () => {
    expect(keys(afterClick(ENTRIES, new Set(["b"]), "c", false, false))).toEqual(["c"]);
  });
  it("Ctrl-click adds a value and takes it away again", () => {
    expect(keys(afterClick(ENTRIES, new Set(["a"]), "c", true, false))).toEqual(["a", "c"]);
    expect(keys(afterClick(ENTRIES, new Set(["a", "c"]), "c", true, false))).toEqual(["a"]);
  });
  it("taking away the last chosen value goes back to everything", () => {
    expect(afterClick(ENTRIES, new Set(["a"]), "a", true, false)).toBeNull();
  });
  it("Ctrl-click while everything is shown starts a new choice", () => {
    expect(keys(afterClick(ENTRIES, new Set(["a", "b", "c"]), "a", true, false))).toEqual(["a"]);
  });
});
