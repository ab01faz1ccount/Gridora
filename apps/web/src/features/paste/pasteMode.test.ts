import { describe, expect, it } from "vitest";
import { isOwnCopy, readMode, writeMode } from "./pasteMode";

describe("paste mode", () => {
  it("remembers a mode and forgets it", () => {
    expect(readMode()).toBeNull();
    writeMode("formats");
    expect(readMode()).toBe("formats");
    writeMode(null);
    expect(readMode()).toBeNull();
  });
  it("knows our own copy by its text and sheet", () => {
    const c = { sheetId: "s", bounds: { r0: 0, c0: 0, r1: 1, c1: 1 }, text: "a\tb" };
    expect(isOwnCopy(c, "s", "a\tb")).toBe(true);
    expect(isOwnCopy(c, "s", "other")).toBe(false);
    expect(isOwnCopy(c, "t", "a\tb")).toBe(false);
    expect(isOwnCopy(null, "s", "a")).toBe(false);
  });
});
