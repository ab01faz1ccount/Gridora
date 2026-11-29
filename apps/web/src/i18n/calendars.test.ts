import { describe, expect, it } from "vitest";
import vectors from "./calendar-vectors.json";
import { formatIso, isoToYmd, parseDateText } from "./calendars";

// Rows come from the engine's own calendar code (packages/engine/.../formula/calendars.py): what a cell shows
// must equal what a formula such as YEAR() or MONTH() reads.
const rows = vectors.rows as [string, number, number, number, number, number, number][];

describe("calendars agree with the engine", () => {
  it.each(["hijri", "jalali"] as const)("%s: every golden day, both directions", (cal) => {
    const off = cal === "hijri" ? 1 : 4;
    for (const row of rows) {
      const [iso] = row;
      const want = { y: row[off]!, m: row[off + 1]!, d: row[off + 2]! };
      expect(isoToYmd(iso, cal), `${iso} -> ${cal}`).toEqual(want);
      const text = `${want.y}/${want.m}/${want.d}`;
      const inRange = want.y >= 1200 && want.y <= 1600; // typed years are only read in this range
      if (inRange) expect(parseDateText(text, cal), `${text} (${cal}) -> ${iso}`).toBe(iso);
    }
  });
  it("is always exactly the same day in the other calendars", () => {
    expect(rows.length).toBeGreaterThan(300);
    for (const [iso] of rows) expect(formatIso(iso, "gregorian")).toBe(iso);
  });
});

describe("parseDateText", () => {
  it("reads Jalali, Gregorian and Hijri by year", () => {
    expect(parseDateText("1405/08/23", "jalali")).toBe("2026-11-14");
    expect(parseDateText("2026-11-14", "jalali")).toBe("2026-11-14");
    expect(parseDateText("2026/11/14", "hijri")).toBe("2026-11-14");
    expect(parseDateText("1448/06/03", "hijri")).toBe("2026-11-14");
    expect(parseDateText("1448/06/03", "jalali")).not.toBe("2026-11-14"); // overlapping years: the chosen calendar decides
    expect(parseDateText("1405/08/23", "hijri")).not.toBe("2026-11-14");
  });
  it("accepts Persian and Arabic digits and the usual separators", () => {
    expect(parseDateText("۱۴۰۵/۰۸/۲۳", "jalali")).toBe("2026-11-14");
    expect(parseDateText("١٤٠٥-٨-٢٣", "jalali")).toBe("2026-11-14");
    expect(parseDateText(" 1405.8.23 ", "jalali")).toBe("2026-11-14");
  });
  it("knows leap years: 30 Esfand exists in 1403, not in 1404", () => {
    expect(parseDateText("1403/12/30", "jalali")).toBe("2025-03-20");
    expect(parseDateText("1404/12/30", "jalali")).toBeNull();
  });
  it.each(["2026-02-30", "2026-13-01", "1650/01/01", "1850-01-01", "12/5/2026", "hello", "1405/08", "1405/08/23/1", "0912"])(
    "keeps %s as text",
    (text) => expect(parseDateText(text, "jalali")).toBeNull(),
  );
});
