// Building a saved tool from steps the person has just configured in the task panel.
// A step's parameters stay as they were; the ones the person marks "ask every time" are replaced by
// {"$input": name} placeholders and declared as tool inputs (see packages/dataops/.../tools.py).
import type { PipelineStep, ToolInput } from "@contracts";
import { create } from "zustand";

export type Json = null | boolean | number | string | Json[] | { [k: string]: Json };
export type Path = (string | number)[];

/** A parameter value that could be asked at run time. */
export interface Leaf { path: Path; value: string | number | boolean; kind: "column" | "value" }

const isObj = (v: unknown): v is { [k: string]: Json } => typeof v === "object" && v !== null && !Array.isArray(v);

/** Every text, number or yes/no value inside `params` (a text equal to a column name counts as a column). */
export function leaves(params: Json, columns: readonly string[], path: Path = []): Leaf[] {
  if (typeof params === "string") return [{ path, value: params, kind: columns.includes(params) ? "column" : "value" }];
  if (typeof params === "number" || typeof params === "boolean") return [{ path, value: params, kind: "value" }];
  if (Array.isArray(params)) return params.flatMap((v, i) => leaves(v, columns, [...path, i]));
  if (isObj(params)) return Object.entries(params).flatMap(([k, v]) => leaves(v, columns, [...path, k]));
  return [];
}

export interface Ask { path: Path; kind: "column" | "value"; label: string }

function put(node: Json, path: Path, replacement: Json): Json {
  const [head, ...rest] = path;
  if (head === undefined) return replacement;
  if (Array.isArray(node) && typeof head === "number") return node.map((v, i) => (i === head ? put(v, rest, replacement) : v));
  if (isObj(node) && typeof head === "string") return { ...node, [head]: put(node[head] ?? null, rest, replacement) };
  return node;
}

export interface DraftStep { step: PipelineStep; inputs: ToolInput[] }

/** The step to save, with each asked value replaced by a placeholder. `taken` are the input names already used. */
export function makeStep(
  type: string, schemaVersion: number, label: string, params: Json, asks: readonly Ask[], taken: ReadonlySet<string>,
): DraftStep {
  let out = params;
  const inputs: ToolInput[] = [];
  const used = new Set(taken);
  for (const a of asks) {
    let n = used.size + 1; // `used` already counts the inputs made so far
    while (used.has(`input_${n}`)) n++;
    const name = `input_${n}`;
    used.add(name);
    out = put(out, a.path, { $input: name });
    inputs.push({ name, kind: a.kind, label: a.label.trim() || name, required: true });
  }
  return { step: { type, schema_version: schemaVersion, label, params: isObj(out) ? out : {} }, inputs };
}

/** Text typed in a run form to the value the operation expects (numbers stay numbers; "007" stays text). */
export function runValue(text: string): string | number | boolean {
  const s = text.trim();
  if (/^-?(0|[1-9]\d*)(\.\d+)?$/.test(s)) return Number(s);
  if (s === "true") return true;
  if (s === "false") return false;
  return text;
}

interface DraftState {
  steps: DraftStep[];
  add: (s: DraftStep) => void;
  remove: (i: number) => void;
  clear: () => void;
}
export const useToolDraft = create<DraftState>((set) => ({
  steps: [],
  add: (s) => set((st) => ({ steps: [...st.steps, s] })),
  remove: (i) => set((st) => ({ steps: st.steps.filter((_, j) => j !== i) })),
  clear: () => set({ steps: [] }),
}));

export function draftInputs(steps: readonly DraftStep[]): ToolInput[] {
  return steps.flatMap((s) => s.inputs);
}

/** The plain-language name of one value of an operation ("Row 1 is the column headers"), taken from the operation catalog;
 *  the technical name is the last resort. */
export function leafLabel(catalog: Readonly<Record<string, string>>, type: string, path: Path): string {
  const names = path.filter((x): x is string => typeof x === "string");
  const last = names[names.length - 1] ?? "";
  const exact = catalog[`ops.${type}.params.${names.join(".")}.title`] ?? catalog[`ops.${type}.params.${names.join(".")}.items.title`];
  if (exact) return exact;
  const tail = new RegExp(`^ops\\.[^.]+\\.params\\.(?:[^.]+\\.)*${last.replace(/[^a-z_0-9]/gi, "")}\\.title$`);
  const any = Object.keys(catalog).find((k) => tail.test(k));
  return (any ? catalog[any] : undefined) ?? last.replace(/_/g, " ");
}

/** The value as a person reads it: yes/no for switches, the option's own label for choices. */
export function leafValue(catalog: Readonly<Record<string, string>>, type: string, path: Path, value: string | number | boolean,
  words: { yes: string; no: string }): string {
  if (typeof value === "boolean") return value ? words.yes : words.no;
  const names = path.filter((x): x is string => typeof x === "string");
  return catalog[`ops.${type}.params.${names.join(".")}.options.${String(value)}`] ?? String(value);
}
