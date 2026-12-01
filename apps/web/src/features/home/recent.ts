// "Recent files" without a workspace screen: every file of every workspace, one card per lineage
// (an upload and the versions saved from it are one file), newest first.
import type { FileRecord } from "@contracts";
import { useQueries } from "@tanstack/react-query";
import { api } from "@/api/client";
import { useWorkspaces } from "@/api/hooks";

export interface RecentFile {
  /** the newest version: what opening the card opens */
  file: FileRecord;
  versions: number;
}

export const isUserFile = (f: FileRecord): boolean => f.kind === "workbook" || f.kind === "original";

/** One entry per lineage (root = follow parent_id), the newest version of each, most recent first. */
export function lineages(files: readonly FileRecord[]): RecentFile[] {
  const byId = new Map(files.map((f) => [f.id, f]));
  const rootOf = (f: FileRecord): string => {
    let cur = f;
    for (let i = 0; i < 100 && cur.parent_id && byId.has(cur.parent_id); i++) cur = byId.get(cur.parent_id)!;
    return cur.id;
  };
  const groups = new Map<string, RecentFile>();
  for (const f of files.filter(isUserFile)) {
    const k = rootOf(f);
    const g = groups.get(k);
    if (!g) groups.set(k, { file: f, versions: 1 });
    else {
      g.versions += 1;
      if (f.created_at > g.file.created_at) g.file = f;
    }
  }
  return [...groups.values()].sort((a, b) => (a.file.created_at < b.file.created_at ? 1 : -1));
}

export function useRecentFiles() {
  const ws = useWorkspaces();
  const results = useQueries({
    queries: (ws.data ?? []).map((w) => ({
      queryKey: ["files", w.id],
      queryFn: () => api.get<FileRecord[]>(`/workspaces/${w.id}/files`),
    })),
  });
  const loading = ws.isPending || results.some((r) => r.isPending);
  const failed = ws.isError || results.some((r) => r.isError);
  const files = results.flatMap((r) => r.data ?? []);
  return { recent: lineages(files), loading, failed, workspaces: ws.data ?? [], refetch: () => { void ws.refetch(); results.forEach((r) => void r.refetch()); } };
}
