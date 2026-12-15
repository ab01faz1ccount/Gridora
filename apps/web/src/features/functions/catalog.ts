// The function library: which functions the app explains and builds for the person (math and statistics so far).
// The data lives in catalog.json; the engine test (packages/engine/tests/unit/test_function_catalog.py) checks every
// function exists, its arguments fit the engine, and its example gives the documented result.
import { normalizeText } from "@/features/operations/searchOps";
import raw from "./catalog.json";

export type ArgKind = "range" | "number" | "text" | "criteria" | "choice" | "value" | "condition";

export interface FnArg {
  kind: ArgKind;
  fa: string;
  en: string;
  hint?: string;
  optional?: boolean;
  /** several values may be given, separated by commas */
  more?: boolean;
  choices?: { v: string; fa: string }[];
}

export interface FnSpec {
  id: string;
  cat: string;
  fa: string;
  en: string;
  sum: string;
  sum_en: string;
  kw?: string[];
  args: FnArg[];
  /** The result fills several cells next to and below the one it is typed in */
  spill?: boolean;
  /** An old name kept for old workbooks: found by search, not listed; says which function does the same today */
  legacy?: string;
  /** Needs an expression of its own, so no form can build it; the library explains it and shows the example only */
  manual?: boolean;
  example: { formula: string; result: number | string | null; show?: string; sample?: boolean | "db"; volatile?: boolean };
}

export interface FnCategory {
  id: string;
  group: string;
  fa: string;
  en: string;
}

export const CATEGORIES = raw.categories as FnCategory[];
export const FUNCTIONS = raw.functions as FnSpec[];

/** The table every "sample" example refers to; shown beside the example. */
export const SAMPLE: (string | number)[][] = [
  [10, "سیب", 1, 2],
  [20, "گلابی", 2, 4],
  [30, "سیب", 3, 5],
  [40, "گلابی", 4, 4],
  [50, "سیب", 5, 5],
];

/** The table the database functions' examples refer to (J1:L6) and their condition area (N1:N2). */
export const SAMPLE_DB = {
  table: [["محصول", "قیمت", "تعداد"], ["سیب", 100, 5], ["گلابی", 80, 3], ["سیب", 120, 2], ["موز", 60, 10], ["گلابی", 90, 4]] as (string | number)[][],
  condition: [["محصول"], ["سیب"], [""], ["محصول"], ["موز"]] as string[][],
};

const byId = new Map(FUNCTIONS.map((f) => [f.id, f]));
export const functionById = (id: string): FnSpec | undefined => byId.get(id);

/** Functions a person can now reach without typing a formula. */
export const LIBRARY_IDS: ReadonlySet<string> = new Set(FUNCTIONS.map((f) => f.id));

const score = (f: FnSpec, words: string[], cat: string): number => {
  const names = [normalizeText(f.fa), normalizeText(f.en), f.id.toLowerCase()];
  const kws = (f.kw ?? []).map(normalizeText);
  const rest = normalizeText(`${f.sum} ${f.sum_en} ${cat}`);
  let total = 0;
  for (const w of words) {
    let best = 0;
    for (const n of names) {
      if (n === w) best = Math.max(best, 10);
      else if (n.startsWith(w)) best = Math.max(best, 9);
      else if (n.includes(w)) best = Math.max(best, 8);
    }
    for (const k of kws) {
      if (k === w) best = Math.max(best, 9);
      else if (k.includes(w)) best = Math.max(best, 6);
    }
    if (best === 0 && rest.includes(w)) best = 2;
    if (best === 0) return 0;
    total += best;
  }
  return total;
};

/** Best matches first; an empty query returns nothing (the caller shows categories then). */
export function searchFunctions(query: string, limit = 30): FnSpec[] {
  const words = normalizeText(query).toLowerCase().split(" ").filter(Boolean);
  if (words.length === 0) return [];
  const catName = new Map(CATEGORIES.map((c) => [c.id, `${c.fa} ${c.en}`]));
  // an old name ranks below the function that replaces it
  return FUNCTIONS.map((f) => ({ f, s: score(f, words, normalizeText(catName.get(f.cat) ?? "")) * (f.legacy ? 0.6 : 1) }))
    .filter((x) => x.s > 0)
    .sort((a, b) => b.s - a.s || a.f.fa.localeCompare(b.f.fa, "fa"))
    .slice(0, limit)
    .map((x) => x.f);
}
