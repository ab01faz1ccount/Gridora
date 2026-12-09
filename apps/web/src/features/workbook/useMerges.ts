import { useQuery } from "@tanstack/react-query";
import { getMergeRanges } from "@/api/panels";

export interface MergeBox { r0: number; c0: number; r1: number; c1: number }

/** The merged ranges of the sheet, drawn by the grid. Empty while unknown or when the engine has none. */
export function useMerges(workbookId: string, sheetId: string, version: number): MergeBox[] {
  const q = useQuery({
    queryKey: ["merges-full", workbookId, sheetId, version], staleTime: 0, retry: false,
    queryFn: () => getMergeRanges(workbookId, sheetId),
  });
  return q.data?.ranges ?? [];
}
