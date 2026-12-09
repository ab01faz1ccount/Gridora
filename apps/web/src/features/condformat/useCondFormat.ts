import type { CellLook, ConditionalFormat, ConditionalLook } from "@contracts";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import type { CSSProperties } from "react";
import { useMemo } from "react";
import { getConditionalFormats, getConditionalLook } from "@/api/panels";
import { lookCss, quantize } from "./rules";

/** The sheet's colour rules. Empty while unknown (an engine without them answers with an error: no rules then). */
export function useConditionalFormats(workbookId: string, sheetId: string, version: number): ConditionalFormat[] {
  const q = useQuery({
    queryKey: ["cond-formats", workbookId, sheetId, version], staleTime: 0, retry: false,
    queryFn: () => getConditionalFormats(workbookId, sheetId),
  });
  return q.data?.rules ?? [];
}

/** The colours the rules give to the cells in view: a function from a cell to its look (nothing when no rule shows). */
export function useConditionalLook(
  workbookId: string, sheetId: string, version: number, rules: ConditionalFormat[],
  viewport: { r0: number; r1: number; c0: number; c1: number } | null,
): ((r: number, c: number) => CSSProperties | undefined) | undefined {
  const drawn = rules.some((r) => r.kind !== "other");
  const w = viewport ? quantize(viewport) : null;
  const q = useQuery<ConditionalLook>({
    queryKey: ["cond-look", workbookId, sheetId, version, w?.r0, w?.c0, w?.rows, w?.cols], staleTime: 0, retry: false,
    enabled: drawn && w !== null, placeholderData: keepPreviousData,
    queryFn: () => getConditionalLook(workbookId, sheetId, w!),
  });
  return useMemo(() => {
    if (!drawn || !q.data || q.data.cells.length === 0) return undefined;
    const map = new Map<number, CSSProperties>();
    q.data.cells.forEach((c: CellLook) => map.set(c.r * 16384 + c.c, lookCss(c)));
    return (r: number, c: number) => map.get(r * 16384 + c);
  }, [drawn, q.data]);
}
