import { describe, expect, it } from "vitest";
import { editFor, parseCellInput } from "./parseInput";

describe("parseCellInput", () => {
  it("empty input clears the cell", () => {
    expect(parseCellInput("")).toEqual({});
  });

  it("numbers, including Persian digits and separators, are sent as Latin numbers", () => {
    expect(parseCellInput("42")).toEqual({ value: { k: "num", n: 42 } });
    expect(parseCellInput(" -3.5 ")).toEqual({ value: { k: "num", n: -3.5 } });
    expect(parseCellInput("۱۲۳٫۵")).toEqual({ value: { k: "num", n: 123.5 } });
    expect(parseCellInput("۱٬۲۳۴")).toEqual({ value: { k: "num", n: 1234 } });
    expect(parseCellInput("1e3")).toEqual({ value: { k: "num", n: 1000 } });
  });

  it("a number too large for a finite value stays text instead of failing on the server", () => {
    expect(parseCellInput("1e999")).toEqual({ value: { k: "str", s: "1e999" } });
  });

  it("booleans are case-insensitive", () => {
    expect(parseCellInput("true")).toEqual({ value: { k: "bool", b: true } });
    expect(parseCellInput("False")).toEqual({ value: { k: "bool", b: false } });
  });

  it("a leading = makes a formula (Persian digits and function names become the ones the engine reads)", () => {
    expect(parseCellInput("=SUM(A1:A3)")).toEqual({ formula: "=SUM(A1:A3)" });
    expect(parseCellInput("=۱+۲")).toEqual({ formula: "=1+2" })
    expect(parseCellInput("=جمع(A1:A3)")).toEqual({ formula: "=SUM(A1:A3)" });
  });

  it("a leading apostrophe forces text", () => {
    expect(parseCellInput("'007")).toEqual({ value: { k: "str", s: "007" } });
    expect(parseCellInput("'=A1")).toEqual({ value: { k: "str", s: "=A1" } });
  });

  it("everything else is text, spaces kept", () => {
    expect(parseCellInput("علی")).toEqual({ value: { k: "str", s: "علی" } });
    expect(parseCellInput("  hi ")).toEqual({ value: { k: "str", s: "  hi " } });
    expect(parseCellInput("1,5")).toEqual({ value: { k: "str", s: "1,5" } }); // ambiguous: not guessed
  });

  it("a whole date becomes a real date, in the calendar its year belongs to", () => {
    expect(parseCellInput("1405/08/23")).toEqual({ value: { k: "date", iso: "2026-11-14" } });
    expect(parseCellInput("۱۴۰۵/۰۸/۲۳")).toEqual({ value: { k: "date", iso: "2026-11-14" } });
    expect(parseCellInput("2026-11-14")).toEqual({ value: { k: "date", iso: "2026-11-14" } });
    expect(parseCellInput("1448/06/03", { calendar: "hijri" })).toEqual({ value: { k: "date", iso: "2026-11-14" } });
  });

  it("a date that does not exist, or is not a whole date, stays text", () => {
    expect(parseCellInput("2026-02-30")).toEqual({ value: { k: "str", s: "2026-02-30" } });
    expect(parseCellInput("1404/12/30")).toEqual({ value: { k: "str", s: "1404/12/30" } });
    expect(parseCellInput("due 1405/08/23")).toEqual({ value: { k: "str", s: "due 1405/08/23" } });
  });

  it("a Text cell keeps everything as typed: leading zeros, dates, formulas", () => {
    expect(parseCellInput("09121234567", { asText: true })).toEqual({ value: { k: "str", s: "09121234567" } });
    expect(parseCellInput("1405/08/23", { asText: true })).toEqual({ value: { k: "str", s: "1405/08/23" } });
    expect(parseCellInput("=1+1", { asText: true })).toEqual({ value: { k: "str", s: "=1+1" } });
    expect(parseCellInput("", { asText: true })).toEqual({});
  });

  it("editFor attaches the position", () => {
    expect(editFor(2, 3, "7")).toEqual({ r: 2, c: 3, value: { k: "num", n: 7 } });
    expect(editFor(0, 0, "")).toEqual({ r: 0, c: 0 });
    expect(editFor(1, 1, "007", { asText: true })).toEqual({ r: 1, c: 1, value: { k: "str", s: "007" } });
  });

  it("keeps every digit of identifiers: leading zeros and long numbers stay text, ordinary numbers do not", () => {
    for (const t of ["0912", "007", "۰۹۱۲۳۴۵", "6037997812345678"]) expect(parseCellInput(t)).toEqual({ value: { k: "str", s: t } });
    expect(parseCellInput("0")).toEqual({ value: { k: "num", n: 0 } });
    expect(parseCellInput("0.5")).toEqual({ value: { k: "num", n: 0.5 } });
    expect(parseCellInput("120")).toEqual({ value: { k: "num", n: 120 } });
  });
});
