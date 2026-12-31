import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef } from "react";
import { api } from "@/api/client";
import { useListSaver } from "@/features/workbook/listSaver";

/** Free text laid over a sheet, anchored to a cell (offsets in px). Part of the page, not of the cell history. */
export interface TextBox {
  id: string;
  r: number;
  c: number;
  dx: number;
  dy: number;
  w: number;
  h: number;
  text: string;
  size: number;
  bold: boolean;
  color: string;
}

export const COLORS = ["#000000", "#cc0000", "#1a5fb4", "#26a269", "#e5a50a", "#813d9c"] as const;
export const MIN_W = 40, MIN_H = 24, LIMIT = 4000;

const path = (wb: string, sheet: string) => `/workbooks/${wb}/sheets/${sheet}/text-boxes`;
const clamp = (n: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, Math.round(n)));

/** Keep a box inside what the server accepts. */
export const fit = (b: TextBox): TextBox => ({
  ...b,
  dx: clamp(b.dx, -LIMIT, LIMIT), dy: clamp(b.dy, -LIMIT, LIMIT),
  w: clamp(b.w, MIN_W, 2000), h: clamp(b.h, MIN_H, 2000), size: clamp(b.size, 8, 72),
});

export const newBox = (r: number, c: number): TextBox => ({
  id: `b${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`,
  r, c, dx: 12, dy: 12, w: 200, h: 60, text: "", size: 14, bold: false, color: "#000000",
});

/** The sheet's boxes, and a way to save a new list (saved a moment after the last change). */
export function useTextBoxes(wb: string, sheet: string): { boxes: TextBox[]; save: (next: TextBox[]) => void } {
  const qc = useQueryClient();
  const key = ["text-boxes", wb, sheet];
  const q = useQuery({ queryKey: key, retry: false, queryFn: () => api.get<{ boxes: TextBox[] }>(path(wb, sheet)) });
  const put = useListSaver(key, path(wb, sheet), "boxes");
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  const save = useCallback((next: TextBox[]) => {
    const list = next.map(fit);
    qc.setQueryData<object>(key, (old) => ({ ...old, boxes: list }));
    clearTimeout(timer.current);
    timer.current = setTimeout(() => { void put(list).catch(() => undefined); }, 500);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [qc, wb, sheet, put]);
  return { boxes: q.data?.boxes ?? [], save };
}
