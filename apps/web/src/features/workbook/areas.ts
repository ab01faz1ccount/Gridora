// The five areas of the workbook screen (docs/PROBLEMS_PLAN.md P9). Each task keeps its plain-language name; the
// areas only decide where a button lives. "format" has no buttons of its own: it shows the format bar.
import type { IconName } from "@/components/icons";
import { readChoice, writeChoice } from "@/state/prefs";

export const AREA_KEYS = ["data", "analyze", "format", "review", "share"] as const;
export type AreaKey = (typeof AREA_KEYS)[number];

export type TaskKey =
  | "operations" | "tables" | "filter" | "find" | "freeze" | "structure" | "validation" | "condformat" | "rowheight" | "share" | "borders"
  | "charts" | "pivot" | "group"
  | "history" | "explain" | "health" | "report"
  | "export" | "print" | "tools" | "prices" | "textbox";

/** Which tasks sit in which area, in the order they are shown. Every task appears in exactly one area. */
export const AREAS: Record<AreaKey, readonly TaskKey[]> = {
  data: ["operations", "tables", "filter", "find", "freeze", "structure", "validation", "prices", "textbox"],
  analyze: ["charts", "pivot", "group"],
  format: ["borders", "condformat", "rowheight"],
  review: ["history", "explain", "health", "report"],
  share: ["export", "print", "tools", "share"],
};

export const TASK_ICONS: Record<TaskKey, IconName> = {
  operations: "tools", tables: "tables", filter: "filter", find: "find", freeze: "freeze", structure: "structure", validation: "validation", condformat: "condformat", rowheight: "structure", share: "export", borders: "tables",
  charts: "charts", pivot: "tables", group: "structure",
  history: "history", explain: "explain", health: "health", report: "report",
  export: "export", print: "export", tools: "tools", prices: "tools", textbox: "structure",
};

/** Tasks that open the task search on a word instead of a panel of their own ("pivot" opens the pivot form itself). */
export const SEARCH_TASKS: Partial<Record<TaskKey, string>> = { group: "group" };

export function readArea(): AreaKey {
  const v = readChoice("area");
  return (AREA_KEYS as readonly string[]).includes(v ?? "") ? (v as AreaKey) : "data";
}

export function writeArea(a: AreaKey): void {
  writeChoice("area", a);
}
