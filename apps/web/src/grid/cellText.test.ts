import type { Cell } from "@contracts";
import { describe, expect, it } from "vitest";
import { cellDisplay, type DisplayPrefs } from "./cellText";

const P: DisplayPrefs = { digits: "persian", calendar: "jalali", locale: "fa", trueText: "درست", falseText: "نادرست" };
const str = (s: string, f?: string): Cell => ({ r: 0, c: 0, v: { k: "str", s }, f: f ?? null }) as Cell;

describe("digits in text a formula built", () => {
  it("show in the chosen digit set", () => {
    expect(cellDisplay(str("بهای 1,250 تومان", '"x"&TEXT(1250,"#,##0")'), P).text).toBe("بهای ۱٬۲۵۰ تومان");
    expect(cellDisplay(str("a1", "A2"), { ...P, digits: "latin" }).text).toBe("a1");
  });
  it("leave typed text alone", () => {
    expect(cellDisplay(str("کد 123"), P).text).toBe("کد 123");
  });
});
