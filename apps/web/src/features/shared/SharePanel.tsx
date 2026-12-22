/** Share a read-only link: make one (the secret is shown once), see the live ones, stop one. */
import { EmptyState } from "@/components/Feedback";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { createShare, listShares, revokeShare } from "@/api/panels";
import { errorKey } from "@/api/errors";
import { Button } from "@/components/Button";
import { useT } from "@/i18n";
import { formatDate } from "@/i18n/format";
import { usePrefs } from "@/state/prefs";
import { useUi } from "@/state/ui";

const EXPIRY = [["never", null], ["7", 7], ["30", 30], ["90", 90]] as const;

export function SharePanel({ workbookId, onClose }: { workbookId: string; onClose: () => void }) {
  const t = useT();
  const { locale, digits, calendar } = usePrefs();
  const shown = (iso: string) => formatDate(iso, { calendar, digits, locale });
  const qc = useQueryClient();
  const [expiry, setExpiry] = useState<string>("never");
  const [url, setUrl] = useState<string | null>(null);
  const links = useQuery({ queryKey: ["shares", workbookId], queryFn: () => listShares(workbookId), retry: false });
  const fail = (e: unknown) => useUi.getState().pushToast("error", t(errorKey(e)));
  const make = useMutation({
    mutationFn: () => createShare(workbookId, EXPIRY.find(([k]) => k === expiry)?.[1] ?? null),
    onSuccess: (r) => {
      setUrl(`${window.location.origin}${r.path}`);
      void qc.invalidateQueries({ queryKey: ["shares", workbookId] });
    },
    onError: fail,
  });
  const stop = useMutation({
    mutationFn: (id: string) => revokeShare(workbookId, id),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["shares", workbookId] }),
    onError: fail,
  });
  const copy = () => {
    if (url) navigator.clipboard?.writeText(url).then(() => useUi.getState().pushToast("info", t("share.copied")), () => undefined);
  };
  return (
    <section className="panel" aria-labelledby="share-title">
      <header className="panel-head">
        <h2 id="share-title">{t("share.title")}</h2>
        <Button onClick={onClose} aria-label={t("shell.panelClose")}>{t("shell.panelClose")}</Button>
      </header>
      <p className="muted">{t("share.hint")}</p>
      <label className="field">{t("share.expires")}
        <select value={expiry} onChange={(e) => setExpiry(e.target.value)}>
          {EXPIRY.map(([k]) => <option key={k} value={k}>{t(`share.expiry.${k}`)}</option>)}
        </select>
      </label>
      <div className="op-row">
        <Button onClick={() => make.mutate()} disabled={make.isPending}>{t("share.create")}</Button>
      </div>
      {url ? (
        <div role="status">
          <p>{t("share.once")}</p>
          <input type="text" readOnly value={url} aria-label={t("share.link")} dir="ltr" onFocus={(e) => e.currentTarget.select()} />
          <Button onClick={copy}>{t("share.copy")}</Button>
        </div>
      ) : null}
      <h3>{t("share.live")}</h3>
      {(links.data ?? []).length === 0 ? <EmptyState icon="export" title={t("share.none")} hint={t("empty.shareHint")} /> : (
        <ul className="share-links">
          {(links.data ?? []).map((l) => (
            <li key={l.id}>
              <span>{shown(l.created_at)}</span>{" "}
              <span className="muted">{l.expires_at ? t("share.until", { date: shown(l.expires_at) }) : t("share.noExpiry")}</span>{" "}
              <Button onClick={() => stop.mutate(l.id)} disabled={stop.isPending}>{t("share.stop")}</Button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
