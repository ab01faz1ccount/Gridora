import type { CellWindow, Validation } from "@contracts";
import { useQuery } from "@tanstack/react-query";
import { getValidations } from "@/api/panels";
import { api } from "@/api/client";
import { sourceRect } from "./rules";

/** The sheet's data-validation rules. Empty while unknown (an engine without them answers with an error: no rules then). */
export function useValidations(workbookId: string, sheetId: string, version: number): Validation[] {
  const q = useQuery({
    queryKey: ["validations", workbookId, sheetId, version], staleTime: 0, retry: false,
    queryFn: () => getValidations(workbookId, sheetId),
  });
  return q.data?.validations ?? [];
}

const MAX_SOURCE_CELLS = 500;

/** What a list rule offers: its inline items, or the cells it reads (one column or row of the same sheet).
 *  `null` while a cell list is still being read or when it cannot be read: then nothing is refused. */
export function useListOptions(workbookId: string, sheetId: string, rule: Validation | undefined, version: number): string[] | null {
  const rect = rule && rule.items == null ? sourceRect(rule.source) : null;
  const q = useQuery({
    queryKey: ["list-options", workbookId, sheetId, rule?.source, version], staleTime: 0, retry: false, enabled: rect !== null,
    queryFn: async () => {
      const r = rect!;
      const rows = Math.min(r.r1 - r.r0 + 1, MAX_SOURCE_CELLS);
      const cols = Math.min(r.c1 - r.c0 + 1, 20);
      const win = await api.get<CellWindow>(`/workbooks/${workbookId}/sheets/${sheetId}/cells`, {
        query: { r0: r.r0, c0: r.c0, rows, cols },
      });
      const seen: string[] = [];
      for (const cell of [...win.cells].sort((a, b) => a.r - b.r || a.c - b.c)) {
        const v = cell.v;
        const text = !v ? "" : v.k === "num" ? String(v.n) : v.k === "str" ? v.s : v.k === "bool" ? (v.b ? "TRUE" : "FALSE") : "";
        if (text !== "" && !seen.includes(text)) seen.push(text);
      }
      return seen;
    },
  });
  if (!rule) return null;
  if (rule.items != null) return rule.items;
  return q.data ?? null;
}
