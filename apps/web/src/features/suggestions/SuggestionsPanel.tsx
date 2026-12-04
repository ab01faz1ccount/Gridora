/** "Data health": rule based suggestions for the table (or the selected range). Read only: a suggestion opens the usual
 *  operation panel, with its parameters filled in and its preview, so nothing happens without the person's click. */
import type { SheetMeta, Suggestion } from "@contracts";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { readHidden, suggestionKey, writeHidden } from "./dismissed";
import { errorKey } from "@/api/errors";
import { suggest } from "@/api/panels";
import { Button } from "@/components/Button";
import type { RangeBounds } from "@/grid/selection";
import { localizeDigits } from "@/grid/cellText";
import { useT, type MessageKey } from "@/i18n";
import { targetRange } from "@/features/operations/OperationPanel";
import { usePrefs } from "@/state/prefs";
import { useUi } from "@/state/ui";

interface Props { workbookId: string; sheet: SheetMeta; bounds: RangeBounds; onClose: () => void }

export function SuggestionsPanel({ workbookId, sheet, bounds, onClose }: Props) {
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
  const all = q.data?.suggestions ?? [];
  const shown = all.filter((s) => showHidden || !hidden.has(suggestionKey(s)));
  const hiddenCount = all.filter((s) => hidden.has(suggestionKey(s))).length;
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
      {q.isPending ? <p className="muted" role="status">{t("health.checking")}</p> : null}
      {q.isError ? <p role="alert">{t(errorKey(q.error))}</p> : null}
      {q.data && shown.length === 0 ? <p role="status">{t("health.clean")}</p> : null}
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
