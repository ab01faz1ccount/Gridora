import { useQuery } from "@tanstack/react-query";
import { useCallback } from "react";
import { api } from "@/api/client";
import { useListSaver } from "@/features/workbook/listSaver";

export type SparkKind = "line" | "column" | "winloss";

/** A tiny chart drawn in one cell from a row or a column of values. Part of the page, not of the cell history. */
export interface Sparkline {
  id: string;
  r: number; c: number;
  r0: number; c0: number; r1: number; c1: number;
  kind: SparkKind;
  color: string;
}

export const COLORS = ["#1a5fb4", "#cc0000", "#26a269", "#e5a50a", "#813d9c", "#000000"] as const;
const path = (wb: string, sheet: string) => `/workbooks/${wb}/sheets/${sheet}/sparklines`;

export const newSparkline = (s: Omit<Sparkline, "id">): Sparkline => ({
  ...s, id: `p${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`,
});

export function useSparklines(wb: string, sheet: string): { items: Sparkline[]; save: (next: Sparkline[]) => Promise<void> } {
  const key = ["sparklines", wb, sheet];
  const q = useQuery({ queryKey: key, retry: false, queryFn: () => api.get<{ sparklines: Sparkline[] }>(path(wb, sheet)) });
  const put = useListSaver(key, path(wb, sheet), "sparklines");
  const save = useCallback((next: Sparkline[]) => put(next), [put]);
  return { items: q.data?.sparklines ?? [], save };
}

/** The source of a sparkline must be one row or one column (the server checks it too). */
export function lineOf(b: { r0: number; r1: number; c0: number; c1: number }): boolean {
  return (b.r0 === b.r1) !== (b.c0 === b.c1) || (b.r0 === b.r1 && b.c0 === b.c1);
}
