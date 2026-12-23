// Groups of tasks shown in the "Work with data" hub (WorkHub.tsx). Each task keeps its plain-language name; the groups
// only decide the heading it sits under. There are no tabs any more: one button opens everything.
import type { IconName } from "@/components/icons";

export const AREA_KEYS = ["data", "analyze", "format", "review", "share"] as const;
export type AreaKey = (typeof AREA_KEYS)[number];

export type TaskKey =
  | "operations" | "tables" | "filter" | "find" | "freeze" | "structure" | "validation" | "condformat" | "rowheight" | "share" | "borders"
  | "functions" | "charts" | "pivot" | "pivotreport" | "group"
  | "history" | "explain" | "health" | "report" | "fileextras"
  | "export" | "print" | "tools" | "prices" | "textbox" | "goalseek" | "sparkline" | "shapes" | "tablestyle" | "slicer" | "timeline";

/** Which tasks sit in which area, in the order they are shown. Every task appears in exactly one area. */
export const AREAS: Record<AreaKey, readonly TaskKey[]> = {
  data: ["operations", "tables", "tablestyle", "slicer", "timeline", "filter", "find", "freeze", "structure", "validation", "prices", "textbox"],
  analyze: ["functions", "charts", "pivot", "pivotreport", "group", "goalseek", "sparkline", "shapes"],
  format: ["borders", "condformat", "rowheight"],
  review: ["history", "explain", "health", "report", "fileextras"],
  share: ["export", "print", "tools", "share"],
};

export const TASK_ICONS: Record<TaskKey, IconName> = {
  operations: "tools", tables: "tables", filter: "filter", find: "find", freeze: "freeze", structure: "structure", validation: "validation", condformat: "condformat",
  rowheight: "rowheight", share: "share", borders: "borders",
  functions: "fx", charts: "charts", pivot: "pivot", pivotreport: "pivotreport", group: "group",
  history: "history", explain: "explain", health: "health", report: "report", fileextras: "fileextras",
  export: "export", print: "print", tools: "tools", prices: "prices", textbox: "textbox", goalseek: "goalseek", sparkline: "sparkline", shapes: "shapes",
  tablestyle: "tablestyle", slicer: "slicer", timeline: "timeline",
};


export interface AreaTask {
  label: string;
  onClick: () => void;
  pressed?: boolean;
  disabled?: boolean;
  title?: string;
}

/** Tasks that are really data operations: the hub lists them from the operation catalog instead. */
export const OPERATION_TASKS: readonly TaskKey[] = ["operations", "pivot", "group"];
