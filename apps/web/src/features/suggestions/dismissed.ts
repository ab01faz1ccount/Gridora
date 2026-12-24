/** Suggestions the person hid, remembered in this browser per file. Storage can be unavailable: then nothing is remembered. */
import type { Suggestion } from "@contracts";

const key = (workbookId: string) => `gridora.health.hidden.${workbookId}`;
export const suggestionKey = (s: Pick<Suggestion, "rule" | "columns">) => `${s.rule}:${s.columns.join(",")}`;

export function readHidden(workbookId: string): Set<string> {
  try {
    const raw = window.localStorage.getItem(key(workbookId));
    const list: unknown = raw ? JSON.parse(raw) : [];
    return new Set(Array.isArray(list) ? list.filter((x): x is string => typeof x === "string") : []);
  } catch {
    return new Set();
  }
}

export function writeHidden(workbookId: string, hidden: Set<string>): void {
  try {
    if (hidden.size === 0) window.localStorage.removeItem(key(workbookId));
    else window.localStorage.setItem(key(workbookId), JSON.stringify([...hidden]));
  } catch {
    /* storage unavailable: the hiding lasts until the panel closes */
  }
}

/** Splitting and merging columns is not a task people asked for: cells are merged from the format bar. */
export const NOT_OFFERED: ReadonlySet<string> = new Set(["delimited", "name_parts"]);
