/** Data-validation helpers: which list rule covers a cell, what it offers, and whether a typed value is allowed. */
import type { Validation } from "@contracts";

export function listRuleAt(rules: Validation[] | undefined, r: number, c: number): Validation | undefined {
  return rules?.find((v) => v.kind === "list" && v.ranges.some((x) => r >= x.r0 && r <= x.r1 && c >= x.c0 && c <= x.c1));
}

/** `$D$1:$D$9` or `D1` (a list read from cells of the same sheet) as a rectangle; null for anything else (a name, another sheet). */
export function sourceRect(source: string | null | undefined): { r0: number; c0: number; r1: number; c1: number } | null {
  const m = /^=?\$?([A-Za-z]{1,3})\$?(\d{1,7})(?::\$?([A-Za-z]{1,3})\$?(\d{1,7}))?$/.exec((source ?? "").trim());
  if (!m) return null;
  const col = (s: string) => [...s.toUpperCase()].reduce((n, ch) => n * 26 + ch.charCodeAt(0) - 64, 0) - 1;
  const a = { r: Number(m[2]) - 1, c: col(m[1]!) };
  const b = m[3] ? { r: Number(m[4]) - 1, c: col(m[3]) } : a;
  return { r0: Math.min(a.r, b.r), c0: Math.min(a.c, b.c), r1: Math.max(a.r, b.r), c1: Math.max(a.c, b.c) };
}

/** Is `text` an allowed entry for a list rule? Blank is allowed when the rule says so. Without a known list nothing is refused. */
export function allowed(rule: Validation, options: string[] | null, text: string): boolean {
  if (text.trim() === "") return rule.allow_blank !== false;
  if (options === null) return true;
  return options.some((o) => o.trim() === text.trim());
}

/** The sentence for a refused entry: the file's own message, or a plain default. */
export function refusal(rule: Validation, fallback: string): string {
  return rule.error?.trim() ? rule.error : fallback;
}

/** A "tick box" cell is a two-item list (ticked text, unticked text) marked in the rule's prompt title, which Excel does not show. */
export const CHECK_MARK = "gridora:check";
export const isCheckRule = (v: Validation | undefined): boolean => !!v && v.prompt_title === CHECK_MARK && v.items?.length === 2;
export function checkRuleAt(rules: Validation[] | undefined, r: number, c: number): Validation | undefined {
  const v = listRuleAt(rules, r, c);
  return isCheckRule(v) ? v : undefined;
}
/** The glyph shown before a tick-box cell's text. Empty or the "unticked" text means unticked. */
export const checkGlyph = (rule: Validation, text: string): string => (text.trim() === (rule.items?.[0] ?? "").trim() ? "☑" : "☐");
