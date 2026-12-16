import type { FileExtras } from "@contracts";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";

const NONE: FileExtras = { comments: [], external_links: [] };

/** The comments and links of the opened xlsx file (they do not change while the file is open). */
export function useFileExtras(workbookId: string, enabled: boolean): FileExtras {
  const q = useQuery({
    queryKey: ["file-extras", workbookId], enabled, retry: false, staleTime: 60_000,
    queryFn: () => api.get<FileExtras>(`/workbooks/${workbookId}/file-extras`),
  });
  return q.data ?? NONE;
}
