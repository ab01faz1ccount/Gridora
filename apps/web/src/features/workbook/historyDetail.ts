import type { Cell, CellValue, HistoryEntry } from "@contracts";
import { columnLetters } from "@/grid/geometry";
import type { MessageKey } from "@/i18n";

/** One line of an expanded history step: a cell with what it held before and after, or a sentence made from a key. */
export type DetailLine =
  | { kind: "cell"; ref: string; before: string; after: string }
  | { kind: "text"; key: MessageKey; params: Record<string, string | number> };

export interface Detail { lines: DetailLine[]; more: number }

/** At most this many cells are listed; the rest are counted. */
export const DETAIL_CELLS = 12;

/** A cell as a person would read it: its formula when it has one, else its value; nothing at all is "(empty)". */
export function cellText(c: Cell | undefined, words: { empty: string; yes: string; no: string }): string {
  if (!c) return words.empty;
  if (c.f) return c.f.startsWith("=") ? c.f : `=${c.f}`;
  return valueText(c.v, words);
}

function valueText(v: CellValue | undefined, words: { empty: string; yes: string; no: string }): string {
  if (!v) return words.empty;
  switch (v.k) {
    case "num": return String(v.n);
    case "str": return v.s === "" ? words.empty : v.s;
    case "bool": return v.b ? words.yes : words.no;
    case "err": return v.e;
    case "date": return v.iso;
  }
}

const refOf = (r: number, c: number) => `${columnLetters(c)}${r + 1}`;

const rangeText = (m: readonly [number, number, number, number]) =>
  m[0] === m[2] && m[1] === m[3] ? refOf(m[0], m[1]) : `${refOf(m[0], m[1])}:${refOf(m[2], m[3])}`;

/** What one step changed, from its delta: the cells before and after, merges, rows and columns moved, sheet settings. */
export function describeEntry(e: HistoryEntry, words: { empty: string; yes: string; no: string }): Detail {
  const d = e.delta;
  const lines: DetailLine[] = [];
  let more = 0;
  if (d.kind === "cell_patch") {
    const before = new Map(d.before.map((c) => [`${c.r}:${c.c}`, c]));
    const after = new Map(d.after.map((c) => [`${c.r}:${c.c}`, c]));
    const keys = [...new Set([...before.keys(), ...after.keys()])]
      .map((k) => k.split(":").map(Number) as [number, number])
      .sort((a, b) => a[0] - b[0] || a[1] - b[1]);
    const changed = keys.filter(([r, c]) => cellText(before.get(`${r}:${c}`), words) !== cellText(after.get(`${r}:${c}`), words));
    for (const [r, c] of changed.slice(0, DETAIL_CELLS)) {
      lines.push({ kind: "cell", ref: refOf(r, c), before: cellText(before.get(`${r}:${c}`), words), after: cellText(after.get(`${r}:${c}`), words) });
    }
    more = Math.max(0, changed.length - DETAIL_CELLS);
    for (const m of (d as { merges_added?: [number, number, number, number][] }).merges_added ?? []) {
      lines.push({ kind: "text", key: "history.detail.mergeAdded", params: { range: rangeText(m) } });
    }
    for (const m of (d as { merges_removed?: [number, number, number, number][] }).merges_removed ?? []) {
      lines.push({ kind: "text", key: "history.detail.mergeRemoved", params: { range: rangeText(m) } });
    }
  } else if (d.kind === "sheet_structure") {
    const ch = d.change as { axis?: string; op?: string; at?: number; count?: number };
    if (typeof ch.at === "number" && typeof ch.count === "number") {
      const col = ch.axis === "col";
      const where = col ? columnLetters(ch.at) : String(ch.at + 1);
      const key = `history.detail.${ch.op === "insert" ? "inserted" : "deleted"}${col ? "Cols" : "Rows"}` as MessageKey;
      lines.push({ kind: "text", key, params: { count: ch.count, at: where } });
    }
  } else if (d.kind === "sheet_meta") {
    if (d.what === "row_heights") {
      const rows = Object.keys({ ...(d.rh_before ?? {}), ...(d.rh_after ?? {}) }).map(Number).sort((a, b) => a - b);
      for (const r of rows.slice(0, DETAIL_CELLS)) {
        const b = d.rh_before?.[r], a = d.rh_after?.[r];
        lines.push({ kind: "cell", ref: String(r + 1), before: b === undefined ? words.empty : String(b), after: a === undefined ? words.empty : String(a) });
      }
      more = Math.max(0, rows.length - DETAIL_CELLS);
    } else if (d.what === "validations") {
      const items = (v: (typeof d.before)[number]) => (v.items ?? (v.source ? [v.source] : [])).join("، ");
      lines.push({ kind: "text", key: "history.detail.rulesBefore", params: { count: d.before.length, items: d.before.map(items).join(" | ") || words.empty } });
      lines.push({ kind: "text", key: "history.detail.rulesAfter", params: { count: d.after.length, items: d.after.map(items).join(" | ") || words.empty } });
    } else {
      lines.push({ kind: "text", key: "history.detail.rulesBefore", params: { count: (d.cf_before ?? []).length, items: "" } });
      lines.push({ kind: "text", key: "history.detail.rulesAfter", params: { count: (d.cf_after ?? []).length, items: "" } });
    }
  } else if (d.kind === "page_items") {
    lines.push({ kind: "text", key: "history.detail.pageItems", params: { added: d.added.length, removed: d.removed.length, changed: d.changed.length } });
  } else if (d.kind === "table_version") {
    lines.push({ kind: "text", key: "history.detail.tableVersion", params: { from: d.from_version, to: d.to_version } });
  } else {
    lines.push({ kind: "text", key: "history.detail.snapshot", params: { count: d.cell_count } });
  }
  return { lines, more };
}
