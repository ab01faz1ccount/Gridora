// Typing "=" in a cell: suggests function names as you type and shows which argument you are on.
// Pure functions (tested without the grid); `makeAssist` binds them to the language.

import type { AssistHint, AssistSuggestion, FormulaAssist } from "@/grid/assist";
import { functionById } from "./catalog";
import names from "./names.json";

const ALL = names as string[];
const WORD = /[A-Za-z_][A-Za-z0-9_.]*$/;

/** True when the caret sits inside a quoted text ("...") of the formula. */
const inText = (head: string): boolean => (head.match(/"/g)?.length ?? 0) % 2 === 1;

/** The function-name word just before the caret, or null when none is being typed. */
export function wordAt(draft: string, caret: number): { word: string; start: number } | null {
  if (!draft.startsWith("=")) return null;
  const head = draft.slice(0, caret);
  if (inText(head)) return null;
  const m = WORD.exec(head);
  if (!m) return null;
  const start = m.index;
  if (start > 0 && /[0-9$!'؀-ۿ]/.test(head[start - 1] ?? "")) return null; // part of a sheet name, address or word
  return { word: m[0], start };
}

export function suggestIds(word: string, limit = 7): string[] {
  const w = word.toUpperCase();
  const starts = ALL.filter((n) => n.startsWith(w));
  if (starts.length >= limit) return starts.slice(0, limit);
  const inside = ALL.filter((n) => !n.startsWith(w) && n.includes(w));
  return [...starts, ...inside].slice(0, limit);
}

export function complete(draft: string, caret: number, id: string): { text: string; caret: number } {
  const w = wordAt(draft, caret);
  if (!w) return { text: draft, caret };
  const rest = draft.slice(caret);
  const open = rest.startsWith("(") ? "" : "(";
  const text = `${draft.slice(0, w.start)}${id}${open}${rest}`;
  return { text, caret: w.start + id.length + 1 };
}

/** The innermost function call around the caret and how many arguments come before the caret. */
export function enclosingCall(draft: string, caret: number): { name: string; index: number } | null {
  if (!draft.startsWith("=")) return null;
  const stack: { name: string; index: number }[] = [];
  let quoted = false;
  for (let i = 1; i < caret; i++) {
    const ch = draft[i];
    if (ch === '"') quoted = !quoted;
    else if (quoted) continue;
    else if (ch === "(") {
      const m = WORD.exec(draft.slice(0, i));
      stack.push({ name: m ? m[0].toUpperCase() : "", index: 0 });
    } else if (ch === ")") stack.pop();
    else if ((ch === "," || ch === ";" || ch === "،" || ch === "؛") && stack.length) {
      const top = stack[stack.length - 1];
      if (top) top.index += 1;
    }
  }
  for (let k = stack.length - 1; k >= 0; k--) {
    const c = stack[k];
    if (c?.name) return c;
  }
  return null;
}

export function makeAssist(locale: string): FormulaAssist {
  const fa = locale === "fa";
  return {
    suggest(draft, caret): AssistSuggestion[] {
      const w = wordAt(draft, caret);
      if (!w) return [];
      const ids = suggestIds(w.word);
      // typing the whole name of the only match needs no popup
      if (ids.length === 1 && ids[0] === w.word.toUpperCase() && draft[caret] === "(") return [];
      return ids.map((id) => {
        const f = functionById(id);
        return { id, name: f ? (fa ? f.fa : f.en) : "", summary: f ? (fa ? f.sum : f.sum_en) : "" };
      });
    },
    hint(draft, caret): AssistHint | null {
      const call = enclosingCall(draft, caret);
      if (!call) return null;
      const f = functionById(call.name);
      if (!f || f.args.length === 0) return null;
      const label = (i: number): string => {
        const a = f.args[Math.min(i, f.args.length - 1)];
        return a ? (fa ? a.fa : a.en) : "";
      };
      const last = f.args[f.args.length - 1];
      const shown = Math.max(f.args.length, call.index + 1);
      if (call.index >= f.args.length && !last?.more) return null; // more arguments than the function takes
      const labels = Array.from({ length: Math.min(shown, f.args.length + (last?.more ? 1 : 0)) }, (_, i) => label(i));
      const sep = fa ? "، " : ", ";
      const idx = Math.min(call.index, labels.length - 1);
      const head = `${call.name}(`;
      return {
        before: head + labels.slice(0, idx).map((l) => l + sep).join(""),
        active: labels[idx] ?? "",
        after: labels.slice(idx + 1).map((l) => sep + l).join("") + ")",
      };
    },
    complete,
  };
}
