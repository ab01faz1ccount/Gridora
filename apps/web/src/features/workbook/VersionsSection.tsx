/** Named versions of the file's history: name the current moment ("before cleaning"), go back to one as a new undoable
 *  step, or forget the name. Going back never rewrites anything: Undo gives the later state back. */
import { EmptyState } from "@/components/Feedback";
import type { VersionMark } from "@contracts";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { errorKey } from "@/api/errors";
import { forgetVersion, listVersions, nameVersion } from "@/api/panels";
import { Button } from "@/components/Button";
import { useT } from "@/i18n";
import { usePrefs } from "@/state/prefs";
import { useUi } from "@/state/ui";

interface Props { documentId: string; onRestore: (versionId: string) => Promise<void> }

export function VersionsSection({ documentId, onRestore }: Props) {
  const t = useT();
  const locale = usePrefs((s) => s.locale);
  const toast = useUi((s) => s.pushToast);
  const qc = useQueryClient();
  const key = ["versions", documentId];
  const q = useQuery({ queryKey: key, queryFn: () => listVersions(documentId), retry: false });
  const [name, setName] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const add = useMutation({
    mutationFn: (n: string) => nameVersion(documentId, n),
    onSuccess: () => { setName(""); void qc.invalidateQueries({ queryKey: key }); },
    onError: (e) => toast("error", t(errorKey(e))),
  });
  const forget = useMutation({
    mutationFn: (id: string) => forgetVersion(documentId, id),
    onSuccess: () => void qc.invalidateQueries({ queryKey: key }),
    onError: (e) => toast("error", t(errorKey(e))),
  });
  const when = (iso: string) => {
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? iso
      : new Intl.DateTimeFormat(locale === "fa" ? "fa-IR" : "en", { dateStyle: "short", timeStyle: "short" }).format(d);
  };
  const restore = (v: VersionMark) => {
    setBusy(v.id);
    onRestore(v.id).finally(() => { setBusy(null); void qc.invalidateQueries({ queryKey: key }); });
  };

  return (
    <section aria-labelledby="versions-title">
      <h3 id="versions-title">{t("versions.title")}</h3>
      <p className="muted">{t("versions.hint")}</p>
      <div className="op-row">
        <input type="text" value={name} maxLength={80} aria-label={t("versions.nameLabel")} placeholder={t("versions.namePlaceholder")}
          onChange={(e) => setName(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && name.trim()) add.mutate(name); }} />
        <Button onClick={() => add.mutate(name)} disabled={!name.trim() || add.isPending}>{t("versions.save")}</Button>
      </div>
      {q.isSuccess && q.data.length === 0 ? <EmptyState icon="history" title={t("versions.empty")} hint={t("empty.versionsHint")} /> : null}
      <ul className="op-list">
        {(q.data ?? []).map((v) => (
          <li key={v.id}>
            <div className="op-item">
              <strong dir="auto">{v.name}</strong>
              <span className="muted"><time dateTime={v.created_at}>{when(v.created_at)}</time></span>
              {!v.reachable ? <span className="muted">{t("versions.unreachable")}</span> : null}
              <Button onClick={() => restore(v)} disabled={!v.reachable || busy !== null}>{t("versions.restore")}</Button>
              <Button onClick={() => forget.mutate(v.id)} disabled={forget.isPending}>{t("versions.forget")}</Button>
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}
