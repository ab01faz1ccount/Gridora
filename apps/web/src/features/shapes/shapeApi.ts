import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef } from "react";
import { api } from "@/api/client";
import { useListSaver } from "@/features/workbook/listSaver";

export type ShapeKind = "rect" | "ellipse" | "line" | "arrow" | "picture";

/** A shape or picture laid over a sheet, anchored to a cell (offsets in px). Part of the page, not of the cell history. */
export interface Shape {
  id: string;
  kind: ShapeKind;
  r: number; c: number;
  dx: number; dy: number;
  w: number; h: number;
  fill: string; // "#rrggbb" or "none"
  stroke: string;
  width: number;
  data: string; // pictures: a data URL
}

export const FILLS = ["none", "#dbeafe", "#fee2e2", "#dcfce7", "#fef3c7", "#ede9fe", "#e5e7eb"] as const;
export const STROKES = ["#1a5fb4", "#cc0000", "#26a269", "#e5a50a", "#813d9c", "#000000"] as const;
export const MIN = 8, LIMIT = 4000, MAX_DATA = 440_000;

const path = (wb: string, sheet: string) => `/workbooks/${wb}/sheets/${sheet}/shapes`;
const clamp = (n: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, Math.round(n)));

export const fit = (s: Shape): Shape => ({
  ...s, dx: clamp(s.dx, -LIMIT, LIMIT), dy: clamp(s.dy, -LIMIT, LIMIT), w: clamp(s.w, MIN, 2000), h: clamp(s.h, MIN, 2000),
});

export const newShape = (kind: ShapeKind, r: number, c: number, data = "", size?: { w: number; h: number }): Shape => ({
  id: `h${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`,
  kind, r, c, dx: 12, dy: 12,
  w: size?.w ?? (kind === "line" || kind === "arrow" ? 160 : 140),
  h: size?.h ?? (kind === "line" || kind === "arrow" ? 24 : 90),
  fill: kind === "rect" || kind === "ellipse" ? "#dbeafe" : "none", stroke: "#1a5fb4", width: 2, data,
});

export function useShapes(wb: string, sheet: string): { shapes: Shape[]; save: (next: Shape[]) => Promise<void> } {
  const qc = useQueryClient();
  const key = ["shapes", wb, sheet];
  const q = useQuery({ queryKey: key, retry: false, queryFn: () => api.get<{ shapes: Shape[] }>(path(wb, sheet)) });
  const put = useListSaver(key, path(wb, sheet), "shapes");
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  const save = useCallback(async (next: Shape[]) => {
    const list = next.map(fit);
    qc.setQueryData<object>(key, (old) => ({ ...old, shapes: list }));
    clearTimeout(timer.current);
    await new Promise<void>((resolve, reject) => {
      timer.current = setTimeout(() => {
        put(list).then(resolve, reject);
      }, 400);
    }).catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [qc, wb, sheet, put]);
  return { shapes: q.data?.shapes ?? [], save };
}
