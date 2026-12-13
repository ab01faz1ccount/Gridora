import type { HistoryEntry } from "@contracts";
import { useHistory } from "@/api/hooks";
import { Button } from "@/components/Button";
import { useT } from "@/i18n";
import type { MessageKey } from "@/i18n";
import { formatNumber } from "@/i18n/format";
import { usePrefs } from "@/state/prefs";
import { describeEntry } from "./historyDetail";
import { VersionsSection } from "./VersionsSection";

type T = ReturnType<typeof useT>;

/**
 * Entries are labelled by the server. A label that is a catalog key ("history.cell_edit") is shown
 * in the person's language; the others (operation names) come from the server and are shown as given.
 */
export function entryLabel(e: HistoryEntry, t: T, digits: Parameters<typeof formatNumber>[1]): string {
  if (e.label === "history.cell_edit") {
    const count = Number((e.operation.params as { count?: unknown } | undefined)?.count);
    const base = t("history.cell_edit");
    return Number.isFinite(count) && count > 0
      ? `${base} (${t("history.cellsCount", { count: formatNumber(count, digits, 0) })})`
      : base;
  }
  const key = e.label as MessageKey;
  return e.label.startsWith("history.") ? (t(key) === e.label ? e.label : t(key)) : e.label;
}

/** The change list of one document; `limit` shows only the latest few (the home screen's quick look). */
export function HistoryList({ id, limit, filter }: { id: string; limit?: number; filter?: (e: HistoryEntry) => boolean }) {
  const t = useT();
  const digits = usePrefs((s) => s.digits);
  const locale = usePrefs((s) => s.locale);
  const q = useHistory(id, true);
  const all = (q.data?.pages ?? []).flat().filter((e) => (filter ? filter(e) : true));
  const entries = limit ? all.slice(0, limit) : all;
  const when = (iso: string) => {
    const d = new Date(iso);
    return Number.isNaN(d.getTime())
      ? iso
      : new Intl.DateTimeFormat(locale === "fa" ? "fa-IR" : "en", { dateStyle: "short", timeStyle: "short" }).format(d);
  };
  return (
    <>
      {q.isPending ? <p className="muted">{t("common.loading")}</p> : null}
      {q.isError ? <p role="alert">{t("history.loadError")}</p> : null}
      {q.isSuccess && entries.length === 0 ? <p className="muted">{t(filter ? "tools.usedEmpty" : "history.empty")}</p> : null}
      <ol className="history-list">
        {entries.map((e) => (
          <li key={e.id} className={e.undone ? "history-undone" : undefined}>
            <div dir="auto">{entryLabel(e, t, digits)}</div>
            <div className="muted history-meta">
              <time dateTime={e.created_at}>{when(e.created_at)}</time>
              {e.undone ? <> · {t("history.undone")}</> : null}
            </div>
            <EntryDetail entry={e} />
          </li>
        ))}
      </ol>
      {!limit && q.hasNextPage ? (
        <Button onClick={() => void q.fetchNextPage()} disabled={q.isFetchingNextPage}>{t("history.more")}</Button>
      ) : null}
    </>
  );
}

/** The cells (or rows, merges, rules) a step changed, with what they held before and after; built only when opened. */
function EntryDetail({ entry }: { entry: HistoryEntry }) {
  const t = useT();
  const digits = usePrefs((s) => s.digits);
  const num = (v: string | number) => (typeof v === "number" ? formatNumber(v, digits, 0) : v);
  return (
    <details className="history-detail">
      <summary>{t("history.detail.show")}</summary>
      <DetailBody entry={entry} num={num} />
    </details>
  );
}

function DetailBody({ entry, num }: { entry: HistoryEntry; num: (v: string | number) => string }) {
  const t = useT();
  const d = describeEntry(entry, { empty: t("history.detail.empty"), yes: t("history.detail.yes"), no: t("history.detail.no") });
  if (d.lines.length === 0) return <p className="muted">{t("history.detail.none")}</p>;
  return (
    <ul className="history-lines">
      {d.lines.map((l, i) => l.kind === "cell" ? (
        <li key={i}>
          <bdi dir="ltr" className="history-ref">{l.ref}</bdi>
          <span className="muted">{t("history.detail.before")}:</span> <bdi dir="auto" className="history-old">{l.before}</bdi>
          {" → "}
          <span className="muted">{t("history.detail.after")}:</span> <bdi dir="auto" className="history-new">{l.after}</bdi>
        </li>
      ) : (
        <li key={i}>{t(l.key, Object.fromEntries(Object.entries(l.params).map(([k, v]) => [k, num(v)])))}</li>
      ))}
      {d.more > 0 ? <li className="muted">{t("history.detail.more", { count: num(d.more) })}</li> : null}
    </ul>
  );
}

export function HistoryPanel({ id, onClose, onRestore }: {
  id: string; onClose: () => void; onRestore?: (versionId: string) => Promise<void>;
}) {
  const t = useT();
  return (
    <section className="panel" aria-labelledby="history-title">
      <header className="panel-head">
        <h2 id="history-title">{t("history.title")}</h2>
        <Button onClick={onClose} aria-label={t("shell.panelClose")}>{t("shell.panelClose")}</Button>
      </header>
      {onRestore ? <VersionsSection documentId={id} onRestore={onRestore} /> : null}
      <HistoryList id={id} />
    </section>
  );
}
