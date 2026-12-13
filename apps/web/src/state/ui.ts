import { create } from "zustand";
import type { Implementation } from "@/api/client";

export interface Toast {
  id: number;
  kind: "error" | "info" | "success";
  text: string;
}

export type PanelKind = "report" | "history" | "operations" | "export" | "print" | "prices" | "charts" | "tables" | "tools" | "health" | "explain" | "validation" | "condformat" | "rowheight" | "share" | "borders" | null;

/** A suggested task: the operation panel opens on it with its parameters already filled in. */
export interface OpSeed { type: string; params: Record<string, unknown> }

interface UiState {
  panel: PanelKind;
  setPanel: (p: PanelKind) => void;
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
  setPanel: (panel) => set({ panel }),
  opSeed: null,
  setOpSeed: (opSeed) => set({ opSeed }),
  implementation: {},
  setImplementation: (i) => set({ implementation: i }),
  toasts: [],
  pushToast: (kind, text) => set((s) => ({ toasts: [...s.toasts, { id: nextId++, kind, text }] })),
  dismissToast: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
}));
