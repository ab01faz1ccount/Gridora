// Turns what the person filled in into a formula, and says which field is wrong. Nobody types a formula:
// text and conditions are quoted here, Persian digits and commas are understood, references are checked.
import type { FnArg, FnSpec } from "./catalog";

export type FieldError = "required" | "bad" | "gap";
export interface Built {
  /** The formula, or null while something is missing or wrong */
  formula: string | null;
  errors: Record<number, FieldError>;
}

const DIGITS = "۰۱۲۳۴۵۶۷۸۹";
const ARABIC = "٠١٢٣٤٥٦٧٨٩";

export function clean(s: string): string {
  let out = "";
  for (const ch of s.trim()) {
    const p = DIGITS.indexOf(ch);
    const a = ARABIC.indexOf(ch);
    out += p >= 0 ? String(p) : a >= 0 ? String(a) : ch === "٫" ? "." : ch === "٪" ? "%" : ch === "≥" ? ">=" : ch === "≤" ? "<=" : ch === "≠" ? "<>" : ch === "،" || ch === "؛" || ch === ";" ? "," : ch;
  }
  return out;
}

const CELL = String.raw`\$?[A-Za-z]{1,3}\$?[0-9]{1,7}`;
const REF = new RegExp(`^(?:(?:'[^']+'|[A-Za-z_][A-Za-z0-9_.]*)!)?${CELL}(?::${CELL})?$`);
const NUMBER = /^-?[0-9]+(?:\.[0-9]+)?%?$/;
const COMPARE = /^(.+?)\s*(<=|>=|<>|=|<|>)\s*(.+)$/;
const BOOL = /^(TRUE|FALSE)$/i;

export const isRef = (s: string): boolean => REF.test(s);
const upperRef = (s: string): string => s.replace(/(!)?([A-Za-z]{1,3})(\$?[0-9])/g, (_m, bang, col, rest) => `${bang ?? ""}${col.toUpperCase()}${rest}`);

/** One side of a comparison or a plain value: a cell stays a cell, a number a number, other words become text. */
const side = (s: string): string => (isRef(s) ? upperRef(s) : NUMBER.test(s) ? s : BOOL.test(s) ? s.toUpperCase() : quote(s));

const quote = (s: string): string => `"${s.replace(/"/g, '""')}"`;

/** One argument's text, or an error. `v` is what was typed (or picked). */
export function argText(a: FnArg, v: string): string | FieldError {
  const s = clean(v);
  if (s === "") return a.optional ? "" : "required";
  switch (a.kind) {
    case "choice":
      return a.choices?.some((c) => c.v === s) ? s : "bad";
    case "number":
      return NUMBER.test(s) || isRef(s) ? (isRef(s) ? upperRef(s) : s) : "bad";
    case "range": {
      const parts = (a.more ? s.split(",") : [s]).map((p) => p.trim());
      if (parts.some((p) => !(isRef(p) || NUMBER.test(p)))) return "bad";
      return parts.map((p) => (isRef(p) ? upperRef(p) : p)).join(",");
    }
    case "condition": {
      if (isRef(s)) return upperRef(s); // a cell that already holds true/false
      const m = COMPARE.exec(s);
      if (!m) return "bad";
      const [, l = "", op = "", r = ""] = m.map((x) => x.trim());
      if (!(isRef(l) || NUMBER.test(l))) return "bad";
      return `${isRef(l) ? upperRef(l) : l}${op}${side(r)}`;
    }
    case "value": {
      const parts = a.more ? s.split(",").map((p) => p.trim()) : [s];
      if (parts.some((p) => p === "")) return "bad";
      return parts.map(side).join(",");
    }
    case "criteria":
      if (isRef(s)) return upperRef(s); // the address of a cell that holds the condition
      if (NUMBER.test(s)) return s;
      return quote(s);
    case "text":
      return isRef(s) ? upperRef(s) : quote(s);
  }
}

export function buildFormula(fn: FnSpec, values: readonly string[]): Built {
  const errors: Record<number, FieldError> = {};
  const parts: string[] = [];
  let gap = -1;
  fn.args.forEach((a, i) => {
    const r = argText(a, values[i] ?? "");
    if (r === "required" || r === "bad") {
      errors[i] = r;
      return;
    }
    if (r === "") {
      if (gap < 0) gap = i;
      return;
    }
    if (gap >= 0) errors[gap] = "gap"; // an optional field was skipped but a later one is filled
    parts.push(r);
  });
  if (Object.keys(errors).length > 0) return { formula: null, errors };
  return { formula: `=${fn.id}(${parts.join(",")})`, errors };
}
