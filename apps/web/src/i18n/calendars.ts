// Gregorian, Jalali (Solar Hijri) and Hijri dates for display and for typed dates.
// Same rules as the engine (packages/engine/.../formula/calendars.py), so what a cell shows and what a
// formula such as YEAR() or MONTH() reads always agree:
//   Jalali: 33-year arithmetic rule, anchored on 1 Farvardin 1403 = 2024-03-20.
//   Hijri:  the tabular (civil) calendar, epoch 1 Muharram 1 AH = Friday 16 July 622 (Julian).
// Stored values are always Gregorian (an ISO date); a calendar is only how a day is written and read.

export type Cal = "gregorian" | "jalali" | "hijri";

const DAY_MS = 86_400_000;
const J_LEAP = [1, 5, 9, 13, 17, 22, 26, 30];
const J_ANCHOR = 19_802; // 2024-03-20 as days since 1970-01-01
const ORD_1970 = 719_163; // proleptic Gregorian ordinal of 1970-01-01 (0001-01-01 = 1)

const jLeapsBefore = (y: number): number => {
  const n = y - 1;
  const q = Math.floor(n / 33);
  const r = n - q * 33;
  return q * 8 + J_LEAP.filter((x) => x <= r).length;
};
const jLeap = (y: number): boolean => J_LEAP.includes(((y % 33) + 33) % 33);
const jStart = (y: number): number => J_ANCHOR + 365 * (y - 1403) + jLeapsBefore(y) - jLeapsBefore(1403);
const jDim = (y: number, m: number): number => (m <= 6 ? 31 : m <= 11 ? 30 : jLeap(y) ? 30 : 29);
const jMonthOff = (m: number): number => (m <= 7 ? (m - 1) * 31 : 186 + (m - 7) * 30);

const hLeap = (y: number): boolean => (((11 * y + 14) % 30) + 30) % 30 < 11;
const hStart = (y: number): number => (y - 1) * 354 + Math.floor((3 + 11 * y) / 30) + 1_948_440 - 1_721_425 - ORD_1970;
const hDim = (y: number, m: number): number => (m % 2 === 1 || (m === 12 && hLeap(y)) ? 30 : 29);
const hMonthOff = (m: number): number => Math.floor((59 * (m - 1) + 1) / 2);

export interface Ymd {
  y: number;
  m: number;
  d: number;
}

/** Days since 1970-01-01 -> year, month, day in the calendar. */
function fromDays(days: number, cal: Cal): Ymd {
  if (cal === "gregorian") {
    const t = new Date(days * DAY_MS);
    return { y: t.getUTCFullYear(), m: t.getUTCMonth() + 1, d: t.getUTCDate() };
  }
  if (cal === "jalali") {
    let y = Math.floor((days - J_ANCHOR) / 365.2424) + 1403;
    while (jStart(y) > days) y -= 1;
    while (jStart(y + 1) <= days) y += 1;
    const doy = days - jStart(y);
    if (doy < 186) return { y, m: Math.floor(doy / 31) + 1, d: (doy % 31) + 1 };
    const rest = doy - 186;
    return { y, m: Math.floor(rest / 30) + 7, d: (rest % 30) + 1 };
  }
  let y = Math.floor((days - hStart(1)) / 354.36667) + 1;
  while (hStart(y) > days) y -= 1;
  while (hStart(y + 1) <= days) y += 1;
  const doy = days - hStart(y);
  let m = 1;
  while (m < 12 && hMonthOff(m + 1) <= doy) m += 1;
  return { y, m, d: doy - hMonthOff(m) + 1 };
}

/** Year, month, day in the calendar -> days since 1970-01-01, or null when that day does not exist. */
function toDays(cal: Cal, { y, m, d }: Ymd): number | null {
  if (!Number.isInteger(y) || !Number.isInteger(m) || !Number.isInteger(d) || m < 1 || m > 12 || d < 1) return null;
  if (cal === "gregorian") {
    const t = Date.UTC(y, m - 1, d);
    const back = new Date(t);
    return back.getUTCFullYear() === y && back.getUTCMonth() === m - 1 && back.getUTCDate() === d ? t / DAY_MS : null;
  }
  if (cal === "jalali") return d <= jDim(y, m) ? jStart(y) + jMonthOff(m) + d - 1 : null;
  return d <= hDim(y, m) ? hStart(y) + hMonthOff(m) + d - 1 : null;
}

const ISO = /^(\d{4})-(\d{2})-(\d{2})/;

/** The date part of an ISO date or date-time, as year, month, day in the calendar (null: not a date). */
export function isoToYmd(iso: string, cal: Cal): Ymd | null {
  const m = ISO.exec(iso);
  if (!m) return null;
  const days = toDays("gregorian", { y: Number(m[1]), m: Number(m[2]), d: Number(m[3]) });
  return days === null ? null : fromDays(days, cal);
}

const pad = (n: number, w = 2): string => String(n).padStart(w, "0");

/** 1405/08/23 (Jalali, Hijri) or 2026-11-14 (Gregorian), Latin digits; the caller picks the digit set. */
export function formatIso(iso: string, cal: Cal): string | null {
  const p = isoToYmd(iso, cal);
  if (!p) return null;
  return cal === "gregorian" ? `${pad(p.y, 4)}-${pad(p.m)}-${pad(p.d)}` : `${pad(p.y, 4)}/${pad(p.m)}/${pad(p.d)}`;
}

const DIGITS: Record<string, string> = {};
"۰۱۲۳۴۵۶۷۸۹".split("").forEach((c, i) => (DIGITS[c] = String(i)));
"٠١٢٣٤٥٦٧٨٩".split("").forEach((c, i) => (DIGITS[c] = String(i)));
const TEXT_DATE = /^(\d{3,4})[-/.](\d{1,2})[-/.](\d{1,2})$/;

/**
 * Typed text that is a whole date -> its ISO (Gregorian) date, else null. Which calendar it is written in
 * follows the year, like the engine's date-column detection: 1700 and up is Gregorian, 1200..1600 is Jalali.
 * Hijri years overlap Jalali ones (1447 AH is about 1404 SH), so Hijri is read only when the chosen calendar
 * is Hijri. Years in between, and dates that do not exist (30 Esfand in a common year), stay text.
 */
export function parseDateText(text: string, chosen: Cal): string | null {
  const s = text.trim().replace(/[۰-۹٠-٩]/g, (c) => DIGITS[c] ?? c);
  const m = TEXT_DATE.exec(s);
  if (!m) return null;
  const ymd = { y: Number(m[1]), m: Number(m[2]), d: Number(m[3]) };
  const cal: Cal | null = ymd.y >= 1700 ? "gregorian" : ymd.y >= 1300 && ymd.y <= 1600 && chosen === "hijri" ? "hijri"
    : ymd.y >= 1200 && ymd.y <= 1600 ? "jalali" : null;
  if (cal === null) return null;
  const days = toDays(cal, ymd);
  if (days === null) return null;
  const g = fromDays(days, "gregorian");
  if (g.y < 1900 || g.y > 9999) return null; // Excel's range
  return `${pad(g.y, 4)}-${pad(g.m)}-${pad(g.d)}`;
}
