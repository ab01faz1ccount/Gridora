import type { MessageKey } from "@/i18n";
import type { OpSeed, PanelKind } from "@/state/ui";

/** What a person can do about one thing found in the file: a plain explanation and, where there is one, the panel to go to. */
export interface CompatHelp { help: MessageKey; action?: { label: MessageKey; panel: Exclude<PanelKind, null>; seed?: OpSeed } }

export const COMPAT_HELP: Readonly<Record<string, CompatHelp>> = {
  "xlsx.vba_project": { help: "compat.help.vba", action: { label: "compat.act.fileextras", panel: "fileextras" } },
  "xlsx.pivot_table": { help: "compat.help.pivot", action: { label: "compat.act.pivot", panel: "operations", seed: { type: "pivot", params: {} } } },
  "xlsx.chart": { help: "compat.help.chart", action: { label: "compat.act.chart", panel: "charts" } },
  "xlsx.chartsheet": { help: "compat.help.chart", action: { label: "compat.act.chart", panel: "charts" } },
  "xlsx.drawing": { help: "compat.help.drawing", action: { label: "compat.act.fileextras", panel: "fileextras" } },
  "xlsx.image": { help: "compat.help.image", action: { label: "compat.act.fileextras", panel: "fileextras" } },
  "xlsx.external_link": { help: "compat.help.external", action: { label: "compat.act.fileextras", panel: "fileextras" } },
  "xlsx.connections": { help: "compat.help.external" },
  "xlsx.custom_xml": { help: "compat.help.keptOnly" },
  "xlsx.ext_list": { help: "compat.help.keptOnly" },
  "xlsx.embedded_object": { help: "compat.help.keptOnly" },
  "xlsx.slicer": { help: "compat.help.keptOnly" },
  "xlsx.comments": { help: "compat.help.comments", action: { label: "compat.act.fileextras", panel: "fileextras" } },
  "xlsx.threaded_comments": { help: "compat.help.comments", action: { label: "compat.act.fileextras", panel: "fileextras" } },
  "xlsx.table": { help: "compat.help.table" },
  "xlsx.workbook_protection": { help: "compat.help.protection" },
  "xlsx.sheet_protection": { help: "compat.help.protection" },
  "xlsx.hyperlinks": { help: "compat.help.hyperlinks" },
  "xlsx.defined_name": { help: "compat.help.names", action: { label: "compat.act.fileextras", panel: "fileextras" } },
  "xlsx.merged_cells": { help: "compat.help.merges", action: { label: "compat.act.merges", panel: "health" } },
  "xlsx.conditional_format": { help: "compat.help.condformat", action: { label: "compat.act.condformat", panel: "condformat" } },
  "xlsx.data_validation": { help: "compat.help.validation", action: { label: "compat.act.validation", panel: "validation" } },
  "xlsx.auto_filter": { help: "compat.help.filter" },
  "xlsx.formulas_not_recalculated": { help: "compat.help.formulas", action: { label: "compat.act.explain", panel: "explain" } },
  "xlsx.cached_values_stale": { help: "compat.help.formulas", action: { label: "compat.act.explain", panel: "explain" } },
  "formula.unsupported_function": { help: "compat.help.unsupportedFn", action: { label: "compat.act.explain", panel: "explain" } },
  "xlsx.array_formula": { help: "compat.help.arrayFormula", action: { label: "compat.act.explain", panel: "explain" } },
};

/** The number a report message starts with ("3 merged range(s) ..."), or null. */
export const leadingCount = (message: string): number | null => {
  const m = /^(\d+)\b/.exec(message);
  return m ? Number(m[1]) : null;
};
