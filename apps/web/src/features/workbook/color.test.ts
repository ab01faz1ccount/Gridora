import { describe, expect, it } from "vitest";
import { hexToHsl, hslToHex, normalizeHex } from "./color";

describe("colour maths", () => {
  it("normalises hex input", () => {
    expect(normalizeHex("c7ff2e")).toBe("#C7FF2E");
    expect(normalizeHex("#abc")).toBe("#AABBCC");
    expect(normalizeHex("#12345")).toBeNull();
    expect(normalizeHex("zzzzzz")).toBeNull();
  });
  it("known colours go to HSL and back", () => {
    expect(hexToHsl("#FF0000")).toEqual({ h: 0, s: 100, l: 50 });
    expect(hslToHex({ h: 120, s: 100, l: 50 })).toBe("#00FF00");
    expect(hslToHex({ h: 240, s: 100, l: 50 })).toBe("#0000FF");
    expect(hexToHsl("#808080").s).toBe(0);
  });
  it("a round trip keeps the colour (within a step of rounding)", () => {
    for (const hex of ["#C7FF2E", "#0A0A0A", "#96BF8A", "#F7F7F1", "#6F7780", "#123456"]) {
      const back = hslToHex(hexToHsl(hex));
      const d = [1, 3, 5].map((i) => Math.abs(parseInt(back.slice(i, i + 2), 16) - parseInt(hex.slice(i, i + 2), 16)));
      expect(Math.max(...d)).toBeLessThanOrEqual(1);
    }
  });
});
