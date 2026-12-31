// Saving a list that lies over a sheet (shapes, text boxes, sparklines). Saves go one after
// another, each naming the version it was made from (`rev`): if another tab saved in between,
// the server refuses instead of throwing that work away.
import type { QueryClient, QueryKey } from "@tanstack/react-query";
import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useRef } from "react";
import { api, ApiError } from "@/api/client";
import { useUi } from "@/state/ui";
import { useT } from "@/i18n";

type Stored = { rev?: string | null };

export async function putList(qc: QueryClient, key: QueryKey, path: string, field: string, list: unknown[]): Promise<void> {
  const base = qc.getQueryData<Stored>(key)?.rev ?? undefined;
  const saved = await api.put<Stored>(path, { [field]: list, base_rev: base });
  qc.setQueryData<Stored>(key, (old) => ({ ...(old ?? {}), [field]: list, rev: saved?.rev }));
}

export function useListSaver(key: QueryKey, path: string, field: string): (list: unknown[]) => Promise<void> {
  const qc = useQueryClient();
  const push = useUi((s) => s.pushToast);
  const t = useT();
  const queue = useRef<Promise<unknown>>(Promise.resolve());
  const id = JSON.stringify(key);
  return useCallback((list: unknown[]) => {
    const next = queue.current.then(() => putList(qc, key, path, field, list));
    queue.current = next.catch(() => undefined);
    return next.catch(async (e: unknown) => {
      if (e instanceof ApiError && e.code === "version_conflict") push("error", t("pageItems.conflict"));
      await qc.invalidateQueries({ queryKey: key });
      throw e;
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [qc, id, path, field, push, t]);
}
