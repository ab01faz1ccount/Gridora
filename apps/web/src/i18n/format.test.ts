import { describe, expect, it } from "vitest";
import { formatDate, formatNumber, normalizeNumericInput } from "./format";

describe("normalizeNumericInput", () => {
  it.each([
    ["۱۲۳", "123"],
    ["٤٥٦", "456"],
    ["۱٬۲۳۴٫۵", "1234.5"],
    ["1,234,567.5", "1234567.5"],
    ["-۷", "-7"],
    ["−7", "-7"],
    ["۱e۳", "1e3"],
    [" 42 ", "42"],
  ])("%s -> %s", (input, out) => {
    expect(normalizeNumericInput(input)).toBe(out);
  });

  it.each([
    "=SUM(۱+۲)", // formulas are never rewritten
    "علی۱۲", // digits inside words stay
    "1,5", // ambiguous: left for the server to judge, not guessed
    "۱۲ ۳۴",
    "abc",
    "",
    "1.2.3",
  ])("leaves %j unchanged", (input) => {
    expect(normalizeNumericInput(input)).toBe(input);
  });
});

describe("formatNumber", () => {
  it("uses the chosen digit set and keeps the value", () => {
    expect(formatNumber(1234.5, "latin")).toBe("1,234.5");
    expect(formatNumber(1234.5, "persian")).toMatch(/^[۰-۹٬٫]+$/);
    expect(formatNumber(1234.5, "persian")).toContain("۱");
    expect(formatNumber(12, "arabic")).toBe("١٢");
  });
});

describe("formatDate", () => {
  const iso = "2026-11-14T10:00:00Z";
  it("gregorian, jalali and hijri write the same day differently", () => {
    expect(formatDate(iso, { calendar: "gregorian", digits: "latin", locale: "en" })).toBe("2026-11-14");
    expect(formatDate(iso, { calendar: "jalali", digits: "latin", locale: "fa" })).toBe("1405/08/23");
    expect(formatDate(iso, { calendar: "hijri", digits: "latin", locale: "fa" })).toBe("1448/06/03");
  });
  it("known days: Nowruz 1403 and 1 Muharram 1446 (tabular calendar, as in the engine)", () => {
    expect(formatDate("2024-03-20", { calendar: "jalali", digits: "latin", locale: "fa" })).toBe("1403/01/01");
    expect(formatDate("2024-07-08", { calendar: "hijri", digits: "latin", locale: "fa" })).toBe("1446/01/01");
  });
  it("persian and arabic digits", () => {
    expect(formatDate(iso, { calendar: "jalali", digits: "persian", locale: "fa" })).toBe("۱۴۰۵/۰۸/۲۳");
    expect(formatDate(iso, { calendar: "jalali", digits: "arabic", locale: "fa" })).toBe("١٤٠٥/٠٨/٢٣");
  });
  it("an unparsable date is returned as is", () => {
    expect(formatDate("nope", { calendar: "jalali", digits: "latin", locale: "fa" })).toBe("nope");
    expect(formatDate("12:30:00", { calendar: "jalali", digits: "latin", locale: "fa" })).toBe("12:30:00");
  });
});
