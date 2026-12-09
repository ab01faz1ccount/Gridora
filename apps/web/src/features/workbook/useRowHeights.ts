import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { getRowHeights } from "@/api/panels";

/** Excel keeps row heights in points; the grid draws pixels. */
export const ptToPx = (pt: number): number => Math.round((pt * 4) / 3);
export const pxToPt = (px: number): number => Math.round(((px * 3) / 4) * 2) / 2;

/** The sheet's custom row heights in pixels (empty while unknown, or on an engine without them). */
export function useRowHeights(workbookId: string, sheetId: string, version: number): Record<number, number> {
  const q = useQuery({
    queryKey: ["row-heights", workbookId, sheetId, version], staleTime: 0, retry: false,
    queryFn: () => getRowHeights(workbookId, sheetId),
  });
  return useMemo(() => {
    const out: Record<number, number> = {};
    for (const [r, pt] of Object.entries(q.data?.row_heights ?? {})) out[Number(r)] = ptToPx(pt);
    return out;
  }, [q.data]);
}
