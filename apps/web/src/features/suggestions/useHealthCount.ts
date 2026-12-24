import type { SheetMeta } from "@contracts";
import { useQuery } from "@tanstack/react-query";
import { suggest } from "@/api/panels";
import { NOT_OFFERED, readHidden, suggestionKey } from "./dismissed";

/**
 * The automatic check only reads this many rows. It runs on the server while holding the file (nothing else can
 * read it meanwhile): on 48,000 rows it kept the sheet blank for ~19 seconds. The panel checks the whole table.
 */
export const AUTO_CHECK_SAMPLE_ROWS = 3_000;

/** How many things the whole table of a sheet could be tidied for, minus the ones the person hid. 0 while unknown. */
export function useHealthCount(workbookId: string, sheet: SheetMeta | undefined): number {
  const rows = Math.min(sheet?.row_count ?? 0, AUTO_CHECK_SAMPLE_ROWS);
  const enabled = Boolean(sheet) && rows > 1;
  const q = useQuery({
    queryKey: ["suggestions-count", workbookId, sheet?.id, rows, sheet?.col_count],
    enabled, retry: false, staleTime: 5 * 60_000, refetchOnWindowFocus: false,
    queryFn: () => suggest(workbookId, {
      source: { kind: "sheet_range", range: { sheet_id: sheet!.id, r0: 0, c0: 0, r1: rows - 1, c1: sheet!.col_count - 1 } },
      limit: 10,
    }),
  });
  if (!q.data) return 0;
  const hidden = readHidden(workbookId);
  return q.data.suggestions.filter((s) => !NOT_OFFERED.has(s.rule) && !hidden.has(suggestionKey(s))).length;
}
