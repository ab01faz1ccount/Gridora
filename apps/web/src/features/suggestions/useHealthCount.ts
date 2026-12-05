import type { SheetMeta } from "@contracts";
import { useQuery } from "@tanstack/react-query";
import { suggest } from "@/api/panels";
import { readHidden, suggestionKey } from "./dismissed";

/** Above this many rows the check is not run by itself (it reads the table): the person opens the panel. */
export const AUTO_CHECK_MAX_ROWS = 200_000;

/** How many things the whole table of a sheet could be tidied for, minus the ones the person hid. 0 while unknown. */
export function useHealthCount(workbookId: string, sheet: SheetMeta | undefined): number {
  const enabled = Boolean(sheet) && (sheet?.row_count ?? 0) > 1 && (sheet?.row_count ?? 0) <= AUTO_CHECK_MAX_ROWS;
  const q = useQuery({
    queryKey: ["suggestions-count", workbookId, sheet?.id, sheet?.row_count, sheet?.col_count],
    enabled, retry: false, staleTime: 5 * 60_000, refetchOnWindowFocus: false,
    queryFn: () => suggest(workbookId, {
      source: { kind: "sheet_range", range: { sheet_id: sheet!.id, r0: 0, c0: 0, r1: sheet!.row_count - 1, c1: sheet!.col_count - 1 } },
      limit: 10,
    }),
  });
  if (!q.data) return 0;
  const hidden = readHidden(workbookId);
  return q.data.suggestions.filter((s) => !hidden.has(suggestionKey(s))).length;
}
