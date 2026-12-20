// Timeline: the dates of a column grouped by Jalali month (or year), and what a click on a period means.
// Pure functions, tested without the page. The calendar is always Jalali (Gregorian and Hijri are only display).
import { isoToYmd } from "@/i18n/calendars";
import type { Criterion, FilterEntry } from "@/features/workbook/FilterMenu";
import { criterionFor } from "@/features/workbook/FilterMenu";

export type Level = "month" | "year";

export interface Period {
  id: number; // year * 100 + month (month level) or year * 100 (year level)
  y: number;
  m: number; // 0 at year level
  keys: string[]; // the distinct date values (filter keys) inside the period
  count: number; // rows
}

const ISO = /^\d{4}-\d{2}-\d{2}/;

/** Every period from the first to the last date (empty ones too, so the strip is continuous). */
export function periodsOf(entries: readonly FilterEntry[], level: Level): Period[] {
  const byId = new Map<number, Period>();
  for (const e of entries) {
    const iso = e.kind === "date" && ISO.test(e.label) ? e.label : null;
    const ymd = iso ? isoToYmd(iso, "jalali") : null;
    if (!ymd) continue;
    const m = level === "month" ? ymd.m : 0;
    const id = ymd.y * 100 + m;
    const p = byId.get(id) ?? { id, y: ymd.y, m, keys: [], count: 0 };
    p.keys.push(e.key);
    p.count += e.count;
    byId.set(id, p);
  }
  if (byId.size === 0) return [];
  const ids = [...byId.keys()];
  const lo = Math.min(...ids);
  const hi = Math.max(...ids);
  const out: Period[] = [];
  let y = Math.floor(lo / 100);
  let m = level === "month" ? lo % 100 : 0;
  for (let guard = 0; guard < 5000; guard++) {
    const id = y * 100 + m;
    if (id > hi) break;
    out.push(byId.get(id) ?? { id, y, m, keys: [], count: 0 });
    if (level === "month" && m < 12) m += 1;
    else { y += 1; m = level === "month" ? 1 : 0; }
  }
  return out;
}

/** The periods that are fully chosen by the current filter (nothing chosen when no filter is on). */
export function chosenPeriods(periods: readonly Period[], entries: readonly FilterEntry[]): Set<number> {
  const out = new Set<number>();
  if (entries.every((e) => e.selected)) return out;
  const on = new Set(entries.filter((e) => e.selected).map((e) => e.key));
  for (const p of periods) if (p.keys.length > 0 && p.keys.every((k) => on.has(k))) out.add(p.id);
  return out;
}

export type ClickMode = "one" | "toggle" | "range";

/**
 * Click: only that period (clicking the only chosen one clears the filter). Ctrl-click: add or remove it.
 * Shift-click: everything from the last clicked period (`anchor`) to this one.
 * Returns the criterion (null = no filter) and the periods that are chosen afterwards.
 */
export function afterPeriodClick(
  periods: readonly Period[], entries: readonly FilterEntry[], chosen: ReadonlySet<number>, id: number,
  mode: ClickMode, anchor: number | null, truncated: boolean,
): { crit: Criterion | null; ids: Set<number> } {
  let next: Set<number>;
  if (mode === "range" && anchor !== null) {
    const [a, b] = anchor <= id ? [anchor, id] : [id, anchor];
    next = new Set(periods.filter((p) => p.id >= a && p.id <= b).map((p) => p.id));
  } else if (mode === "toggle") {
    next = new Set(chosen);
    if (next.has(id)) next.delete(id);
    else next.add(id);
  } else {
    next = chosen.size === 1 && chosen.has(id) ? new Set() : new Set([id]);
  }
  const picked = new Set<string>();
  for (const p of periods) if (next.has(p.id)) p.keys.forEach((k) => picked.add(k));
  if (picked.size === 0) return { crit: null, ids: new Set() };
  return { crit: criterionFor(entries, picked, truncated), ids: next };
}
