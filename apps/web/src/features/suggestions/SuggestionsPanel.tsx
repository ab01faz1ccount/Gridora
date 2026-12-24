/** "Data health": rule based suggestions for the table (or the selected range). Read only: a suggestion opens the usual
 *  operation panel, with its parameters filled in and its preview, so nothing happens without the person's click. */
import type { SheetMeta, Suggestion } from "@contracts";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { NOT_OFFERED, readHidden, suggestionKey, writeHidden } from "./dismissed";
import { errorKey } from "@/api/errors";
import { auditSheet, listMerges, suggest } from "@/api/panels";
import { Button } from "@/components/Button";
import type { RangeBounds } from "@/grid/selection";
import { localizeDigits } from "@/grid/cellText";
import { useT, type MessageKey } from "@/i18n";
import { cellAddress } from "@/features/explain/ExplainPanel";
import { targetRange } from "@/features/operations/OperationPanel";
import { usePrefs } from "@/state/prefs";
import { useUi } from "@/state/ui";

interface Props {
  workbookId: string; sheet: SheetMeta; bounds: RangeBounds; onClose: () => void;
  /** Remove the sheet's merges and copy each top-left value into the cells it covered (one undoable step). */
  onUnmerge?: () => Promise<void>;
  /** Move the grid to a cell (the formula check lists cells). */
  onGo?: (r: number, c: number) => void;
}

export function SuggestionsPanel({ workbookId, sheet, bounds, onClose, onUnmerge, onGo }: Props) {
  const t = useT();
  const digits = usePrefs((s) => s.digits);
  const setPanel = useUi((s) => s.setPanel);
  const setOpSeed = useUi((s) => s.setOpSeed);
  const range = targetRange(sheet, bounds);
  const [round, setRound] = useState(0);
  const [hidden, setHidden] = useState(() => readHidden(workbookId));
  const [showHidden, setShowHidden] = useState(false);
  const q = useQuery({
    queryKey: ["suggestions", workbookId, sheet.id, range.r0, range.c0, range.r1, range.c1, round],
    staleTime: 0, gcTime: 0, retry: false,
    queryFn: () => suggest(workbookId, {
      source: { kind: "sheet_range", range: { sheet_id: sheet.id, r0: range.r0, c0: range.c0, r1: range.r1, c1: range.c1 } },
      limit: 10,
    }),
  });
  const merges = useQuery({
    queryKey: ["merges", workbookId, sheet.id, round], staleTime: 0, gcTime: 0, retry: false,
    queryFn: () => listMerges(workbookId, sheet.id),
  });
  const audit = useQuery({
    queryKey: ["audit", workbookId, sheet.id, round], staleTime: 0, gcTime: 0, retry: false,
    queryFn: () => auditSheet(workbookId, sheet.id),
  });
  const kinds = [...new Set((audit.data?.issues ?? []).map((i) => i.kind))].sort();
  const mergeCount = merges.data?.total ?? 0;
  const [unmerging, setUnmerging] = useState(false);
  const unmerge = () => {
    if (!onUnmerge) return;
    setUnmerging(true);
    onUnmerge().finally(() => { setUnmerging(false); setRound((x) => x + 1); });
  };
  const num = (v: unknown) => localizeDigits(String(v ?? ""), digits);
  const fill = (s: Suggestion) => ({
    n: num(s.evidence["n"]), share: num(Math.round(Number(s.evidence["share"] ?? 0) * 100)),
    d: String(s.evidence["d"] ?? ""), columns: num(s.evidence["columns"] ?? s.columns.length), groups: num(s.evidence["groups"] ?? 1),
  });
  const hide = (s: Suggestion) => {
    const next = new Set(hidden).add(suggestionKey(s));
    setHidden(next);
    writeHidden(workbookId, next);
  };
  const unhideAll = () => {
    setHidden(new Set());
    writeHidden(workbookId, new Set());
    setShowHidden(false);
  };
  const all = (q.data?.suggestions ?? []).filter((s) => !NOT_OFFERED.has(s.rule));
  // one date card for every calendar and every column (the form has the choices), not one per column found
  const jalaliCols = all.filter((s) => s.rule === "jalali_dates").flatMap((s) => s.columns);
  const shown = all.filter((s) => s.rule !== "jalali_dates" && (showHidden || !hidden.has(suggestionKey(s))));
  const hiddenCount = all.filter((s) => hidden.has(suggestionKey(s))).length;
  const openCalendar = () => {
    // the form offers only the columns recognised as dates, not every column of the table
    const dateCols = [...new Set(all.filter((s) => s.rule === "jalali_dates" || s.rule === "dates_as_text").flatMap((s) => s.columns))];
    setOpSeed({
      type: "convert_calendar",
      params: jalaliCols[0] ? { column: jalaliCols[0], direction: "from_jalali", on_error: "null" } : {},
      ...(dateCols.length > 0 ? { onlyColumns: dateCols } : {}),
    });
    setPanel("operations");
  };
  const open = (s: Suggestion) => {
    setOpSeed({ type: s.operation, params: s.params });
    setPanel("operations");
  };

  return (
    <section className="panel" aria-labelledby="health-title">
      <header className="panel-head">
        <h2 id="health-title">{t("health.title")}</h2>
        <Button onClick={() => setRound(round + 1)}>{t("health.again")}</Button>
        <Button onClick={onClose} aria-label={t("shell.panelClose")}>{t("shell.panelClose")}</Button>
      </header>
      <p className="muted">{t(range.whole ? "health.scopeWhole" : "health.scopeSelection")}</p>
      {mergeCount > 0 && onUnmerge ? (
        <div className="op-item" role="group" aria-label={t("health.merges.title")}>
          <strong>{t("health.merges.title")}</strong>
          <span>{t("health.merges.reason", { count: num(mergeCount) })}</span>
          <Button onClick={unmerge} disabled={unmerging}>{t("health.merges.open")}</Button>
        </div>
      ) : null}
      <div className="op-item" role="group" aria-label={t("health.calendar.title")}>
        <strong>{t("health.calendar.title")}</strong>
        <span>{t(jalaliCols.length ? "health.calendar.found" : "health.calendar.reason", { count: num(jalaliCols.length) })}</span>
        {jalaliCols.length ? <span className="muted"><bdi>{jalaliCols.join("، ")}</bdi></span> : null}
        <Button onClick={openCalendar}>{t("health.calendar.open")}</Button>
      </div>
      {kinds.map((kind) => {
        const list = (audit.data?.issues ?? []).filter((i) => i.kind === kind);
        return (
          <div className="op-item" role="group" key={kind} aria-label={t(`audit.${kind}.title` as MessageKey)}>
            <strong>{t(`audit.${kind}.title` as MessageKey)}</strong>
            <span>{t(`audit.${kind}.reason` as MessageKey, { count: num(list.length) })}</span>
            {onGo ? (
              <span>
                {list.slice(0, 5).map((i) => (
                  <Button key={`${i.r}:${i.c}`} onClick={() => onGo(i.r, i.c)}>{t("explain.go", { cell: cellAddress(i.r, i.c) })}</Button>
                ))}
              </span>
            ) : null}
          </div>
        );
      })}
      {audit.data?.truncated ? <p className="muted">{t("audit.truncated")}</p> : null}
      {q.isPending ? <p className="muted" role="status">{t("health.checking")}</p> : null}
      {q.isError ? <p role="alert">{t(errorKey(q.error))}</p> : null}
      {q.data && shown.length === 0 && jalaliCols.length === 0 ? <p role="status">{t("health.clean")}</p> : null}
      {q.data && shown.length > 0 ? (
        <>
          <p role="status">{t("health.found", { count: num(shown.length), rows: num(q.data.rows) })}</p>
          {q.data.sampled ? <p className="muted">{t("health.sampled")}</p> : null}
          <ul className="op-list">
            {shown.map((s) => (
              <li key={`${s.rule}:${s.columns.join(",")}`}>
                <div className="op-item">
                  <strong>{t(`suggest.${s.rule}.title` as MessageKey)}</strong>
                  <span>{t(`suggest.${s.rule}.reason` as MessageKey, fill(s))}</span>
                  {s.columns.length ? <span className="muted"><bdi>{s.columns.join("، ")}</bdi></span> : null}
                  <Button onClick={() => open(s)}>{t("health.open")}</Button>
                  {hidden.has(suggestionKey(s)) ? null : <Button onClick={() => hide(s)}>{t("health.hide")}</Button>}
                </div>
              </li>
            ))}
          </ul>
        </>
      ) : null}
      {hiddenCount > 0 ? (
        <p><Button onClick={() => (showHidden ? unhideAll() : setShowHidden(true))}>{t("health.showHidden", { count: num(hiddenCount) })}</Button></p>
      ) : null}
      <p className="muted">{t("health.note")}</p>
    </section>
  );
}
