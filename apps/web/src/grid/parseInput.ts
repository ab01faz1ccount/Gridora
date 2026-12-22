import type { CellEdit } from "@contracts";
import { normalizeFormula } from "@/features/formula/persianNames";
import { parseDateText } from "@/i18n/calendars";
import { normalizeNumericInput } from "@/i18n/format";
import type { Calendar } from "@/state/prefs";

export type EditPayload = Pick<CellEdit, "value" | "formula">;

const NUMBER = /^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/;

export interface ParseOptions {
  /** The calendar the person works in: it decides how a typed year such as 1447 is read (Jalali or Hijri). */
  calendar?: Calendar;
  /** The cell has the Text format: whatever is typed stays text (leading zeros, long ids, "1/2" ...). */
  asText?: boolean;
}

/**
 * Turns what the person typed into the value of a cell edit. An empty payload clears the cell.
 *
 * - "" -> clear
 * - the cell has the Text format -> text, exactly as typed (even "=1+1" and "007")
 * - "=..." -> formula (the server parses and validates it)
 * - "'text" -> text, with the apostrophe dropped (the usual way to keep "007" as text)
 * - TRUE / FALSE (any case) -> boolean
 * - digits with a leading zero (0912, 007) or 16+ digits -> text, so no digit is lost
 * - a number, also in Persian/Arabic digits and separators -> number (wire values are Latin)
 * - a whole date such as 1405/08/23 or 2026-11-14 (any digits) -> a real date. A year of 1700 or more is
 *   Gregorian and 1200..1600 is Jalali (Hijri when the Hijri calendar is chosen); a date that does not
 *   exist stays text
 * - anything else -> text
 *
 * Percentages and currencies are NOT guessed yet: they stay text.
 */
export function parseCellInput(text: string, opts: ParseOptions = {}): EditPayload {
  if (text === "") return {};
  if (opts.asText) return { value: { k: "str", s: text } };
  if (text.startsWith("=")) return { formula: normalizeFormula(text) };
  if (text.startsWith("'")) return { value: { k: "str", s: text.slice(1) } };
  const upper = text.trim().toUpperCase();
  if (upper === "TRUE") return { value: { k: "bool", b: true } };
  if (upper === "FALSE") return { value: { k: "bool", b: false } };
  const s = normalizeNumericInput(text).trim();
  // Identifiers are not quantities: 0912…, 007 and 16-digit card numbers keep every digit (Excel would eat them).
  // Whole digits only: 0, 0.5, 10 and 1,000 stay numbers.
  if (/^0\d+$/.test(s) || /^\d{16,}$/.test(s)) return { value: { k: "str", s: text.trim() } };
  if (NUMBER.test(s)) {
    const n = Number(s);
    if (Number.isFinite(n)) return { value: { k: "num", n } };
  }
  const iso = parseDateText(text, opts.calendar ?? "gregorian");
  if (iso !== null) return { value: { k: "date", iso } };
  return { value: { k: "str", s: text } };
}

/** One edit for one cell. */
export function editFor(r: number, c: number, text: string, opts: ParseOptions = {}): CellEdit {
  return { r, c, ...parseCellInput(text, opts) };
}
