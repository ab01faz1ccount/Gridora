// Calls behind the Save/Export, Data Table, chart and saved-tool panels.
import type {
  AuditResult, ConditionalFormatList, ConditionalLook, SheetLayout, SharedWorkbook, ShareCreated, ShareLink, ValidationList, CellExplanation, CellHistory, VersionMark, MergeList, ChartData, ChartProfile, ChartSpec, CompatibilityReport, DataTable, FileRecord, FindResult, Job, Range, TablePreview, TableRows, Tool,
  SuggestionRequest, SuggestionResult,
} from "@contracts";
import { useQuery } from "@tanstack/react-query";
import { api } from "./client";

export const downloadUrl = (fileId: string): string => `/api/v1/files/${fileId}/download`;

export const saveWorkbook = (id: string) => api.post<FileRecord>(`/workbooks/${id}/save`);
export const startExport = (id: string, format: "xlsx" | "csv", sheetId?: string) =>
  api.post<Job>(`/workbooks/${id}/export`, { format, sheet_id: sheetId });
export const exportReport = (jobId: string) => api.get<CompatibilityReport>(`/jobs/${jobId}/compatibility`);

// ---- Data Tables
export function useTables(workspaceId: string | undefined) {
  return useQuery({
    queryKey: ["tables", workspaceId],
    enabled: Boolean(workspaceId),
    queryFn: () => api.get<DataTable[]>(`/workspaces/${workspaceId}/tables`),
    retry: false,
  });
}
export const previewFromRange = (workbookId: string, range: Range, headerRow: boolean) =>
  api.post<TablePreview>("/tables/from-range", { workbook_id: workbookId, range, header_row: headerRow, preview: true });
export const createFromRange = (workbookId: string, range: Range, headerRow: boolean, name: string) =>
  api.post<DataTable>("/tables/from-range", { workbook_id: workbookId, range, header_row: headerRow, name });
export const tableRows = (id: string, offset: number, limit: number) =>
  api.get<TableRows>(`/tables/${id}/rows`, { query: { offset, limit } });
export const exportTable = (id: string) => api.post<Job>(`/tables/${id}/export`, { format: "csv" });
// ---- charts
export function useCharts(documentId: string) {
  return useQuery({ queryKey: ["charts", documentId], queryFn: () => api.get<ChartSpec[]>(`/documents/${documentId}/charts`), retry: false });
}
export function useChartData(chartId: string | undefined) {
  return useQuery({ queryKey: ["chart-data", chartId], enabled: Boolean(chartId), retry: false,
    queryFn: () => api.get<ChartData>(`/charts/${chartId}/data`) });
}
export const createChart = (documentId: string, spec: ChartSpec) => api.post<ChartSpec>(`/documents/${documentId}/charts`, spec);
export const updateChart = (id: string, spec: ChartSpec) => api.put<ChartSpec>(`/charts/${id}`, spec);
/** One chart of a workbook. The API has no "get one chart" call, so it is found in the workbook's chart list. */
export function useChart(documentId: string, id: string) {
  return useQuery({
    queryKey: ["charts", documentId], retry: false,
    queryFn: () => api.get<ChartSpec[]>(`/documents/${documentId}/charts`),
    select: (all) => all.find((c) => c.id === id),
  });
}
/** The data of a chart that is not saved yet: the builder's live preview (nothing is stored). */
export const previewChart = (documentId: string, spec: ChartSpec) => api.post<ChartData>(`/documents/${documentId}/charts/preview`, spec);
/** Column facts and suggested charts for a source (docs/DATA_MODEL.md section 8). */
export const profileChartSource = (documentId: string, source: ChartSpec["source"]) =>
  api.post<ChartProfile>(`/documents/${documentId}/charts/profile`, { source });
// ---- suggestions (rule based, read only)
export const suggest = (documentId: string, req: SuggestionRequest) =>
  api.post<SuggestionResult>(`/documents/${documentId}/suggestions`, req);
// ---- named versions and the change log of a cell
export const listVersions = (documentId: string) => api.get<VersionMark[]>(`/documents/${documentId}/versions`);
export const nameVersion = (documentId: string, name: string) =>
  api.post<VersionMark>(`/documents/${documentId}/versions`, { name });
export const forgetVersion = (documentId: string, versionId: string) =>
  api.delete<{ deleted: boolean }>(`/documents/${documentId}/versions/${versionId}`);
export const cellHistory = (workbookId: string, sheetId: string, r: number, c: number) =>
  api.get<CellHistory>(`/workbooks/${workbookId}/sheets/${sheetId}/cells/${r}/${c}/history`);
export const getValidations = (workbookId: string, sheetId: string) =>
  api.get<ValidationList>(`/workbooks/${workbookId}/sheets/${sheetId}/validations`);
export const auditSheet = (workbookId: string, sheetId: string) =>
  api.get<AuditResult>(`/workbooks/${workbookId}/sheets/${sheetId}/audit`);
export const listMerges = (workbookId: string, sheetId: string) =>
  api.get<MergeList>(`/workbooks/${workbookId}/sheets/${sheetId}/merges`, { query: { limit: 1 } });
export const explainCell = (workbookId: string, sheetId: string, r: number, c: number) =>
  api.get<CellExplanation>(`/workbooks/${workbookId}/sheets/${sheetId}/cells/${r}/${c}/explain`);
export const deleteChart = (id: string) => api.delete<void>(`/charts/${id}`);

// ---- saved tools
export function useTools() {
  return useQuery({ queryKey: ["tools"], queryFn: () => api.get<Tool[]>("/tools"), retry: false });
}
export const createTool = (tool: Tool) => api.post<Tool>("/tools", tool);
export const deleteTool = (id: string) => api.delete<void>(`/tools/${id}`);

// ---- find in a sheet
export interface FindOptions { matchCase: boolean; wholeCell: boolean; inFormulas: boolean }
export function findInSheet(
  workbookId: string, sheetId: string, q: string, o: FindOptions,
  after: { r: number; c: number } | undefined, limit: number,
) {
  return api.get<FindResult>(`/workbooks/${workbookId}/sheets/${sheetId}/find`, {
    query: {
      q, limit, match_case: o.matchCase || undefined, whole_cell: o.wholeCell || undefined,
      in_formulas: o.inFormulas || undefined, after_row: after?.r, after_col: after?.c,
    },
  });
}

export const getConditionalFormats = (workbookId: string, sheetId: string) =>
  api.get<ConditionalFormatList>(`/workbooks/${workbookId}/sheets/${sheetId}/conditional-formats`);
export const getConditionalLook = (
  workbookId: string, sheetId: string, w: { r0: number; c0: number; rows: number; cols: number },
) => api.get<ConditionalLook>(`/workbooks/${workbookId}/sheets/${sheetId}/conditional-look`, { query: w });

/** Every merged range of a sheet (the count-only `listMerges` above asks for one). */
export const getMergeRanges = (workbookId: string, sheetId: string) =>
  api.get<MergeList>(`/workbooks/${workbookId}/sheets/${sheetId}/merges`, { query: { limit: 2000 } });

export const getRowHeights = (workbookId: string, sheetId: string) =>
  api.get<SheetLayout>(`/workbooks/${workbookId}/sheets/${sheetId}/row-heights`);

export const getShared = (token: string) => api.get<SharedWorkbook>(`/shared/${token}`);
export const listShares = (workbookId: string) => api.get<ShareLink[]>(`/workbooks/${workbookId}/shares`);
export const createShare = (workbookId: string, expiresInDays: number | null) =>
  api.post<ShareCreated>(`/workbooks/${workbookId}/shares`, { expires_in_days: expiresInDays });
export const revokeShare = (workbookId: string, shareId: string) =>
  api.delete<unknown>(`/workbooks/${workbookId}/shares/${shareId}`);
