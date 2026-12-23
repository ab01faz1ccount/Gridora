import { Icon } from "@/components/Icon";
import type { Workspace } from "@contracts";
import { useQueryClient } from "@tanstack/react-query";
import { useRef, useState, type FormEvent } from "react";
import { api, ApiError } from "@/api/client";
import { errorKey } from "@/api/errors";
import { openFile } from "@/api/hooks";
import { navigate } from "@/app/router";
import { useTools } from "@/api/panels";
import { Button } from "@/components/Button";
import { EmptyState, Skeleton } from "@/components/Feedback";
import { Dialog } from "@/components/Dialog";
import { ImportCard } from "@/features/import/ImportCard";
import { formatSize } from "@/features/import/format";
import { HistoryList } from "@/features/workbook/HistoryPanel";
import { useT } from "@/i18n";
import { formatDate, formatNumber } from "@/i18n/format";
import { useImports } from "@/state/imports";
import { usePrefs } from "@/state/prefs";
import { useUi } from "@/state/ui";
import { useRecentFiles, type RecentFile } from "./recent";

/** The name without its format ending: the server keeps the format when a file is renamed. */
const stem = (name: string): string => name.replace(/\.(xlsx|xlsm|csv)$/i, "");

/**
 * Home: two big actions (new file, upload), then the recent files as cards. Each card opens the file and has a
 * History button that shows the latest changes in place. There is no workspace screen: files live in the
 * user's first workspace (made on first use).
 */
export function HomePage() {
  const t = useT();
  const { locale, digits, calendar } = usePrefs();
  const qc = useQueryClient();
  const push = useUi((s) => s.pushToast);
  const setPanel = useUi((s) => s.setPanel);
  const { recent, loading, failed, workspaces, refetch } = useRecentFiles();
  const entries = useImports((s) => s.entries);
  const start = useImports((s) => s.start);
  const createNew = useImports((s) => s.createNew);
  const [naming, setNaming] = useState<string | null>(null);
  const [historyOf, setHistoryOf] = useState<{ item: RecentFile; workbookId?: string; failed?: boolean } | null>(null);
  const [renaming, setRenaming] = useState<{ item: RecentFile; name: string } | null>(null);
  const [deleting, setDeleting] = useState<RecentFile | null>(null);
  const input = useRef<HTMLInputElement>(null);

  const refreshFiles = () => void qc.invalidateQueries({ queryKey: ["files"] });
  const fail = (e: unknown) => push("error", t(errorKey(e instanceof ApiError ? e : undefined)));

  /** The workspace new files go to: the first one, created on first use. */
  async function targetWorkspace(): Promise<string> {
    const first = workspaces[0];
    if (first) return first.id;
    const made = await api.post<Workspace>("/workspaces", { name: t("home.defaultWorkspace") });
    await qc.invalidateQueries({ queryKey: ["workspaces"] });
    return made.id;
  }

  async function onCreate(e: FormEvent) {
    e.preventDefault();
    const name = (naming ?? "").trim();
    if (!name) return;
    setNaming(null);
    try {
      createNew(await targetWorkspace(), name, refreshFiles);
    } catch (err) {
      fail(err);
    }
  }

  async function onUpload(files: FileList | null) {
    if (!files || files.length === 0) return;
    const list = Array.from(files);
    if (input.current) input.current.value = "";
    try {
      const ws = await targetWorkspace();
      list.forEach((f) => start(ws, f, refreshFiles));
    } catch (err) {
      fail(err);
    }
  }

  async function open(item: RecentFile) {
    try {
      const wb = await openFile(item.file.id);
      navigate(`/workbooks/${wb.id}`);
    } catch (e) {
      fail(e);
    }
  }

  async function showHistory(item: RecentFile) {
    setHistoryOf({ item });
    try {
      const wb = await openFile(item.file.id);
      setHistoryOf({ item, workbookId: wb.id });
    } catch {
      setHistoryOf({ item, failed: true });
    }
  }

  async function onRename(e: FormEvent) {
    e.preventDefault();
    if (!renaming || !renaming.name.trim()) return;
    const { item, name } = renaming;
    setRenaming(null);
    try {
      await api.patch(`/files/${item.file.id}`, { name: name.trim() });
      push("info", t("home.renamed"));
      refreshFiles();
    } catch (err) {
      fail(err);
    }
  }

  async function onDelete() {
    const item = deleting;
    setDeleting(null);
    if (!item) return;
    try {
      await api.delete(`/files/${item.file.id}`, { query: { confirm: "true" } });
      push("info", t("home.deleted"));
      refreshFiles();
    } catch (err) {
      fail(err);
    }
  }

  const showReport = (workbookId: string) => {
    setPanel("report");
    navigate(`/workbooks/${workbookId}`);
  };
  const showTools = (workbookId: string) => {
    setPanel("tools");
    navigate(`/workbooks/${workbookId}`);
  };
  const toolCount = useTools().data?.length ?? 0;

  return (
    <section aria-label={t("nav.home")} className="home">
      <header className="home-hero">
        <span className="home-eyebrow">{t("home.eyebrow")}</span>
        <h1 className="home-title">{t("home.welcome")}</h1>
        <p className="home-sub">{t("home.tagline")}</p>
      </header>

      <div className="home-actions">
        <button type="button" className="action-card" onClick={() => setNaming(t("newFile.defaultName"))}>
          <span className="action-badge" aria-hidden="true"><Icon name="plus" /></span>
          <span className="action-text"><strong>{t("home.new")}</strong><span className="muted">{t("home.newSub")}</span></span>
          <span className="action-arrow" aria-hidden="true"><Icon name="chevronNext" className="ico-flip" /></span>
        </button>
        <button type="button" className="action-card" onClick={() => input.current?.click()}>
          <span className="action-badge" aria-hidden="true"><Icon name="upload" /></span>
          <span className="action-text"><strong>{t("home.import")}</strong><span className="muted">{t("home.importSub")}</span></span>
          <span className="action-arrow" aria-hidden="true"><Icon name="chevronNext" className="ico-flip" /></span>
        </button>
        <input ref={input} type="file" accept=".xlsx,.csv" multiple hidden aria-label={t("import.choose")}
          onChange={(e) => void onUpload(e.target.files)} />
      </div>

      {entries.length > 0 ? (
        <ul className="import-list" aria-live="polite">
          {entries.map((e) => (
            <ImportCard key={e.key} entry={e} autoOpen={entries.length === 1} onOpenWorkbook={(id) => navigate(`/workbooks/${id}`)} onShowReport={showReport} onOpenTools={showTools} toolCount={toolCount} />
          ))}
        </ul>
      ) : null}

      <h2 className="home-heading">{t("home.recent")}</h2>
            {failed ? (
        <p role="alert">{t("home.loadFailed")} <Button onClick={refetch}>{t("common.retry")}</Button></p>
      ) : null}
      {loading ? (
        <ul className="file-grid" aria-hidden="true">
          {[0, 1, 2].map((i) => <li key={i} className="file-card"><Skeleton block="88px" /></li>)}
        </ul>
      ) : null}
      {!loading && !failed && recent.length === 0 ? (
        <EmptyState icon="tables" title={t("home.emptyTitle")} hint={t("home.empty")}
          action={(
            <div className="op-row">
              <Button variant="primary" onClick={() => setNaming(t("newFile.defaultName"))}>{t("home.new")}</Button>
              <Button onClick={() => input.current?.click()}>{t("home.import")}</Button>
            </div>
          )} />
      ) : null}
      {recent.length > 0 ? (
        <ul className="file-grid" aria-label={t("home.recent")}>
          {recent.map((r) => (
            <li key={r.file.id} className="file-card">
              <button type="button" className="file-open" onClick={() => void open(r)}
                aria-label={t("home.cardOpen", { name: r.file.display_name })}>
                <span className="file-icon" aria-hidden="true"><Icon name="sheetFile" /></span>
                <strong className="file-name" dir="auto" title={r.file.display_name}><bdi>{r.file.display_name}</bdi></strong>
                <span className="muted file-meta">
                  {formatSize(r.file.size_bytes, digits)} · {formatDate(r.file.created_at, { calendar, digits, locale })}
                  {r.versions > 1 ? ` · ${t("home.versions", { count: formatNumber(r.versions, digits, 0) })}` : ""}
                </span>
              </button>
              <div className="file-actions">
                <button type="button" className="file-history" onClick={() => void showHistory(r)}
                  aria-label={t("home.historyOf", { name: r.file.display_name })} title={t("home.history")}><Icon name="clock" /></button>
                <button type="button" className="file-history" onClick={() => setRenaming({ item: r, name: stem(r.file.display_name) })}
                  aria-label={t("home.renameOf", { name: r.file.display_name })} title={t("home.rename")}><Icon name="edit" /></button>
                <button type="button" className="file-history file-delete" onClick={() => setDeleting(r)}
                  aria-label={t("home.deleteOf", { name: r.file.display_name })} title={t("home.delete")}><Icon name="trash" /></button>
              </div>
            </li>
          ))}
        </ul>
      ) : null}

      {naming !== null ? (
        <Dialog title={t("home.new")} onClose={() => setNaming(null)}>
          <form onSubmit={(e) => void onCreate(e)}>
            <label className="field">{t("newFile.name")}
              <input value={naming} onChange={(e) => setNaming(e.target.value)} dir="auto" maxLength={120} />
            </label>
            <div className="dialog-actions">
              <Button onClick={() => setNaming(null)}>{t("common.cancel")}</Button>
              <Button type="submit" variant="primary" disabled={!naming.trim()}>{t("newFile.create")}</Button>
            </div>
          </form>
        </Dialog>
      ) : null}

      {renaming ? (
        <Dialog title={t("home.renameOf", { name: renaming.item.file.display_name })} onClose={() => setRenaming(null)}>
          <form onSubmit={(e) => void onRename(e)}>
            <label className="field">{t("home.nameField")}
              <input value={renaming.name} onChange={(e) => setRenaming({ ...renaming, name: e.target.value })} dir="auto" maxLength={120} autoFocus />
            </label>
            <div className="dialog-actions">
              <Button onClick={() => setRenaming(null)}>{t("common.cancel")}</Button>
              <Button type="submit" variant="primary" disabled={!renaming.name.trim()}>{t("common.save")}</Button>
            </div>
          </form>
        </Dialog>
      ) : null}

      {deleting ? (
        <Dialog title={t("home.deleteTitle", { name: deleting.file.display_name })} onClose={() => setDeleting(null)}>
          <p>{t("home.deleteBody")}</p>
          <div className="dialog-actions">
            <Button onClick={() => setDeleting(null)}>{t("common.cancel")}</Button>
            <Button variant="danger" onClick={() => void onDelete()}>{t("home.delete")}</Button>
          </div>
        </Dialog>
      ) : null}

      {historyOf ? (
        <Dialog title={t("home.historyTitle", { name: historyOf.item.file.display_name })} onClose={() => setHistoryOf(null)} size="lg">
          {historyOf.workbookId ? <HistoryList id={historyOf.workbookId} limit={10} /> : null}
          {historyOf.failed ? <p role="alert">{t("history.loadError")}</p> : null}
          {!historyOf.workbookId && !historyOf.failed ? <p className="muted">{t("common.loading")}</p> : null}
          <div className="dialog-actions">
            <Button onClick={() => setHistoryOf(null)}>{t("shell.panelClose")}</Button>
            <Button variant="primary" onClick={() => void open(historyOf.item)}>{t("home.openFile")}</Button>
          </div>
        </Dialog>
      ) : null}
    </section>
  );
}
