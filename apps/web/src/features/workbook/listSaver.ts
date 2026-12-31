// Saving a list that lies over a sheet (shapes, text boxes, sparklines). Each save is a history
// entry, so it goes through the editor's queue, and names the version of the list it was made
// from (`rev`): if another tab saved in between, the server refuses instead of losing that work.
import type { QueryClient, QueryKey } from "@tanstack/react-query";
import { useQueryClient } from "@tanstack/react-query";
import type { HistoryEntry } from "@contracts";
import { useCallback } from "react";
import type { WorkbookEditor } from "@/grid/editing";

type Saved = { rev?: string | null; history_entry?: HistoryEntry | null };
export type ListEditor = Pick<WorkbookEditor, "saveList">;

export function putList(editor: ListEditor, qc: QueryClient, key: QueryKey, path: string, field: string, list: unknown[]): Promise<void> {
  return editor
    .saveList<Saved>(
      path,
      (base_seq) => ({ [field]: list, base_rev: qc.getQueryData<Saved>(key)?.rev ?? undefined, base_seq }),
      // only the version: the list on screen may already be newer than the one just saved
      (saved) => qc.setQueryData<object>(key, (old) => ({ [field]: list, ...old, rev: saved?.rev })),
    )
    .catch(async (e: unknown) => {
      await qc.invalidateQueries({ queryKey: key });
      throw e;
    });
}

export function useListSaver(editor: ListEditor, key: QueryKey, path: string, field: string): (list: unknown[]) => Promise<void> {
  const qc = useQueryClient();
  const id = JSON.stringify(key);
  return useCallback(
    (list: unknown[]) => putList(editor, qc, key, path, field, list),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [editor, qc, id, path, field],
  );
}
