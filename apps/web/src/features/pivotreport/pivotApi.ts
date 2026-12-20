import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback } from "react";
import type { CellsChangedResult } from "@contracts";
import { api } from "@/api/client";

export type Fn = "sum" | "avg" | "count" | "min" | "max";
export type Group = "year" | "month" | "yearmonth" | null;

export interface FieldRef { field: number; group?: Group }
export interface ValueRef { field: number; fn: Fn }
export interface FilterRef { field: number; keep: string[] }

/** A saved pivot report: the source range (header row first), where the result goes and which fields do what. */
export interface Pivot {
  id: string;
  name: string;
  r0: number; c0: number; r1: number; c1: number;
  out_r: number; out_c: number;
  out_r1: number | null; out_c1: number | null;
  rows: FieldRef[]; cols: FieldRef[]; values: ValueRef[]; filters: FilterRef[];
  total_rows: boolean; total_cols: boolean; auto: boolean;
}

export interface FieldInfo {
  index: number; name: string; kind: "number" | "text" | "date" | "mixed" | "empty"; labels: string[]; more: boolean;
}
export interface FieldList { fields: FieldInfo[]; rows: number }
export interface RefreshAnswer { changed: boolean; pivot: Pivot; result: CellsChangedResult | null }

const path = (wb: string, sheet: string) => `/workbooks/${wb}/sheets/${sheet}/pivots`;
export const refreshPath = (wb: string, sheet: string, id: string) => `${path(wb, sheet)}/${id}/refresh`;

export const newPivotId = (): string => `v${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;

export function usePivots(wb: string, sheet: string): { items: Pivot[]; save: (next: Pivot[]) => Promise<void>; reload: () => Promise<void> } {
  const qc = useQueryClient();
  const key = ["pivots", wb, sheet];
  const q = useQuery({ queryKey: key, retry: false, queryFn: () => api.get<{ pivots: Pivot[] }>(path(wb, sheet)) });
  const save = useCallback(async (next: Pivot[]) => {
    await api.put(path(wb, sheet), { pivots: next });
    qc.setQueryData(key, { pivots: next });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [qc, wb, sheet]);
  const reload = useCallback(async () => {
    await qc.invalidateQueries({ queryKey: ["pivots", wb, sheet] });
  }, [qc, wb, sheet]);
  return { items: q.data?.pivots ?? [], save, reload };
}

export const loadFields = (wb: string, sheet: string, s: { r0: number; c0: number; r1: number; c1: number }, blank: string) =>
  api.post<FieldList>(`${path(wb, sheet)}/fields`, { ...s, blank });

/** Does an edit of these cells touch the pivot's source? */
export function touches(p: Pivot, edits: readonly { r: number; c: number }[]): boolean {
  return edits.some((e) => e.r >= p.r0 && e.r <= p.r1 && e.c >= p.c0 && e.c <= p.c1);
}
