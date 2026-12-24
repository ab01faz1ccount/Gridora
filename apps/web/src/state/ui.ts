import { create } from "zustand";
import type { Implementation } from "@/api/client";

export interface Toast {
  id: number;
  kind: "error" | "info" | "success";
  text: string;
}

export type PanelKind = "report" | "history" | "operations" | "export" | "print" | "prices" | "charts" | "tables" | "tools" | "health" | "explain" | "validation" | "condformat" | "share" | "borders" | "functions" | "fileextras" | "goalseek" | "sparkline" | "shapes" | "tablestyle" | "slicer" | "timeline" | "pivotreport" | null;

/** A suggested task: the operation panel opens on it with its parameters already filled in. */
/** `range` (optional): the cells the operation reads, instead of the current selection. */
export interface OpSeed { type: string; params: Record<string, unknown>; range?: { r0: number; c0: number; r1: number; c1: number };
  /** column pickers offer only these names (the ones Data health recognised for this task) */
  onlyColumns?: string[] }

interface UiState {
  panel: PanelKind;
  /** The "Work with data" window (opened from the top bar, Ctrl+K or any menu). */
  hub: boolean;
  /** The Find bar. */
  find: boolean;
  setFind: (open: boolean) => void;
  setHub: (open: boolean) => void;
  setPanel: (p: PanelKind) => void;
  /** The function the library opens on (set from the hub's search) */
  functionPick: string | null;
  setFunctionPick: (id: string | null) => void;
  /** A place to go to (maybe on another sheet): the page switches the sheet, the sheet view scrolls there once. */
  jump: { sheetId: string; r: number; c: number } | null;
  setJump: (j: { sheetId: string; r: number; c: number } | null) => void;
  opSeed: OpSeed | null;
  setOpSeed: (s: OpSeed | null) => void;
  implementation: Implementation;
  setImplementation: (i: Implementation) => void;
  toasts: Toast[];
  pushToast: (kind: Toast["kind"], text: string) => void;
  dismissToast: (id: number) => void;
}

let nextId = 1;

export const useUi = create<UiState>((set) => ({
  panel: null,
  hub: false,
  find: false,
  setFind: (find) => set({ find }),
  setHub: (hub) => set({ hub }),
  setPanel: (panel) => set({ panel }),
  functionPick: null,
  setFunctionPick: (functionPick) => set({ functionPick }),
  jump: null,
  setJump: (jump) => set({ jump }),
  opSeed: null,
  setOpSeed: (opSeed) => set({ opSeed }),
  implementation: {},
  setImplementation: (i) => set({ implementation: i }),
  toasts: [],
  pushToast: (kind, text) => set((s) => ({ toasts: [...s.toasts, { id: nextId++, kind, text }] })),
  dismissToast: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
}));
