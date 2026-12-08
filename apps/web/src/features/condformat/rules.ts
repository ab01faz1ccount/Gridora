/** Colour rules (conditional formats): the choices offered, how a form becomes a rule, and how a rule reads. */
import type { CellLook, ConditionalFormat } from "@contracts";
import type { CSSProperties } from "react";

export const KINDS = ["greaterThan", "lessThan", "between", "equal", "notEqual", "contains", "duplicate", "unique"] as const;
export type CondKind = (typeof KINDS)[number];

/** Looks to choose from: Excel's familiar light fills with a dark text of the same colour. */
export const PRESETS = [
  { key: "red", fill: "#FFC7CE", font: "#9C0006" },
  { key: "yellow", fill: "#FFEB9C", font: "#9C5700" },
  { key: "green", fill: "#C6EFCE", font: "#006100" },
  { key: "blue", fill: "#BDD7EE", font: "#1F4E78" },
  { key: "grey", fill: "#E7E6E6", font: "#404040" },
  { key: "redText", fill: null, font: "#C00000" },
] as const;
export type PresetKey = (typeof PRESETS)[number]["key"];

export interface CondForm { kind: CondKind; v1: string; v2: string; preset: PresetKey; bold: boolean }

export const emptyForm: CondForm = { kind: "greaterThan", v1: "", v2: "", preset: "red", bold: false };

/** Persian and Arabic-Indic digits and decimal marks typed on a local keyboard, as ASCII (a rule compares numbers). */
export function asciiDigits(s: string): string {
  return s.replace(/[۰-۹]/g, (d) => String(d.charCodeAt(0) - 0x06f0)).replace(/[٠-٩]/g, (d) => String(d.charCodeAt(0) - 0x0660))
    .replace(/٫/g, ".");
}

const needsTwo = (k: CondKind) => k === "between";
const needsOne = (k: CondKind) => k !== "duplicate" && k !== "unique";

export function validForm(f: CondForm): boolean {
  if (needsOne(f.kind) && f.v1.trim() === "") return false;
  return !(needsTwo(f.kind) && f.v2.trim() === "");
}

export function buildRule(f: CondForm, range: { r0: number; c0: number; r1: number; c1: number }, sheetId: string): ConditionalFormat {
  const p = PRESETS.find((x) => x.key === f.preset) ?? PRESETS[0];
  const base = {
    ranges: [{ sheet_id: sheetId, ...range }], fill_color: p.fill, font_color: p.font, bold: f.bold, editable: true,
  };
  if (f.kind === "duplicate") return { ...base, kind: "duplicateValues" };
  if (f.kind === "unique") return { ...base, kind: "uniqueValues" };
  if (f.kind === "contains") return { ...base, kind: "containsText", operator: "containsText", text: f.v1.trim() };
  return {
    ...base, kind: "cellIs", operator: f.kind, formula1: asciiDigits(f.v1.trim()),
    formula2: needsTwo(f.kind) ? asciiDigits(f.v2.trim()) : null,
  };
}

/** A value as a person typed it: a formula's quoted text without its quotes. */
export function plain(formula: string | null | undefined): string {
  const t = (formula ?? "").trim();
  return t.length >= 2 && t.startsWith('"') && t.endsWith('"') ? t.slice(1, -1).replaceAll('""', '"') : t;
}

/** The translation key and values that say what a rule does. */
export function describe(rule: ConditionalFormat): { key: string; values: Record<string, string> } {
  if (rule.kind === "cellIs") {
    return { key: `condformat.d.${rule.operator}`, values: { a: plain(rule.formula1), b: plain(rule.formula2) } };
  }
  if (rule.kind === "containsText") return { key: "condformat.d.contains", values: { a: rule.text ?? "" } };
  if (rule.kind === "duplicateValues") return { key: "condformat.d.duplicate", values: {} };
  if (rule.kind === "uniqueValues") return { key: "condformat.d.unique", values: {} };
  return { key: "condformat.d.other", values: {} };
}

export function lookCss(look: Pick<CellLook, "fill_color" | "font_color" | "bold">): CSSProperties {
  const css: CSSProperties = {};
  if (look.fill_color) css.backgroundColor = look.fill_color;
  if (look.font_color) css.color = look.font_color;
  if (look.bold) css.fontWeight = 700;
  return css;
}

/** A window rounded outwards so that scrolling a little does not ask again. */
export function quantize(v: { r0: number; r1: number; c0: number; c1: number }) {
  const r0 = Math.floor(Math.max(0, v.r0) / 50) * 50;
  const c0 = Math.floor(Math.max(0, v.c0) / 8) * 8;
  return {
    r0, c0, rows: Math.min(1000, Math.ceil((v.r1 + 1 - r0) / 50) * 50), cols: Math.min(100, Math.ceil((v.c1 + 1 - c0) / 8) * 8),
  };
}

/** The editable rules that cover a cell (for "remove here"). */
export function coversCell(rule: ConditionalFormat, r: number, c: number): boolean {
  return rule.ranges.some((x) => r >= x.r0 && r <= x.r1 && c >= x.c0 && c <= x.c1);
}
