import type { ExcelChart, ExcelPivot, SheetObjects } from "@contracts";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";

const NONE: { charts: ExcelChart[]; pivots: ExcelPivot[] } = { charts: [], pivots: [] };

/** The charts and pivot tables the opened xlsx file has on a sheet. They read the cells, so they are read again when the sheet changes. */
export function useSheetObjects(workbookId: string, sheetId: string, version: number) {
  const q = useQuery({
    queryKey: ["sheet-objects", workbookId, sheetId, version], retry: false, staleTime: 5_000, placeholderData: (prev) => prev,
    queryFn: () => api.get<SheetObjects>(`/workbooks/${workbookId}/sheets/${sheetId}/objects`),
  });
  return q.data ?? NONE;
}
