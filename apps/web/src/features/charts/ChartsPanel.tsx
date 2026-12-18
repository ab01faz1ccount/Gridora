// Charts of a workbook or a Data Table (docs/UX_SPEC.md F7): make one with the Chart Builder (from the selected
// cells when there are some), look at it, edit it, delete it. The server computes the numbers; the browser only draws.
import { EmptyState } from "@/components/Feedback";
import type { ChartSpec, SheetMeta } from "@contracts";
import { useQueryClient } from "@tanstack/react-query";
import { useMemo, useState, useSyncExternalStore } from "react";
import { errorKey } from "@/api/errors";
import { deleteChart, updateChart, useChartData, useCharts } from "@/api/panels";
import { navigate } from "@/app/router";
import { Button } from "@/components/Button";
import type { BlockCache } from "@/grid/block-cache";
import { columnLetters } from "@/grid/geometry";
import { tableTop } from "@/features/operations/columns";
import type { RangeBounds } from "@/grid/selection";
import { useT, type MessageKey } from "@/i18n";
import { ChartBuilder, type SourceChoice } from "./ChartBuilder";
import { ChartView } from "./ChartView";

const MAX_SHEET_CELLS = 1_000_000;

/** What a workbook chart can read: the selected cells (when it is more than one cell) and the whole sheet. */
export function workbookSources(
  sheet: SheetMeta, bounds: RangeBounds, t: (k: MessageKey, p?: Record<string, string>) => string, top = 0,
): SourceChoice[] {
  const out: SourceChoice[] = [];
  const range = (b: RangeBounds) => ({ sheet_id: sheet.id, r0: b.r0, c0: b.c0, r1: b.r1, c1: b.c1 });
  if (bounds.r1 > bounds.r0 && bounds.c1 > bounds.c0) {
    const label = `${columnLetters(bounds.c0)}${bounds.r0 + 1}:${columnLetters(bounds.c1)}${bounds.r1 + 1}`;
    out.push({ id: "selection", label: t("charts.source.selection", { range: label }), source: { kind: "sheet_range", range: range(bounds) } });
  }
  if (sheet.row_count >= 2 && sheet.col_count >= 2 && sheet.row_count * sheet.col_count <= MAX_SHEET_CELLS) {
    out.push({ id: "sheet", label: t("charts.source.sheet"), source: { kind: "sheet_range", range: range({ r0: Math.min(top, sheet.row_count - 2), c0: 0, r1: sheet.row_count - 1, c1: sheet.col_count - 1 }) } });
  }
  return out;
}

const NO_SUBSCRIBE = () => () => undefined;

export function ChartsPanel({ workbookId, sheet, bounds, onClose, cache }: {
  workbookId: string; sheet: SheetMeta; bounds: RangeBounds; onClose: () => void;
  /** Lets the "whole sheet" source start below a title instead of using the title as the header. */
  cache?: BlockCache;
}) {
  const t = useT();
  const version = useSyncExternalStore(cache?.subscribe ?? NO_SUBSCRIBE, cache?.getVersion ?? (() => 0));
  const top = useMemo(
    () => (cache ? (void version, tableTop((r, c) => cache.getCell(r, c).cell, sheet.row_count, sheet.col_count)) : 0),
    [cache, version, sheet.row_count, sheet.col_count],
  );
  const sources = useMemo(() => workbookSources(sheet, bounds, t, top), [sheet, bounds, t, top]);
  return (
    <section className="panel" aria-labelledby="charts-title">
      <header className="panel-head">
        <h2 id="charts-title">{t("charts.title")}</h2>
        <Button onClick={onClose} aria-label={t("shell.panelClose")}>{t("shell.panelClose")}</Button>
      </header>
      <ChartsManager documentId={workbookId} sources={sources} sheetSpot={{ sheetId: sheet.id, r: bounds.r0, c: bounds.c1 + 2 }}
        onFullscreen={(chartId) => navigate(`/workbooks/${workbookId}/charts/${chartId}`)} />
    </section>
  );
}

/** The list of a document's charts with make / edit / delete. Used for workbooks and for Data Tables. */
export function ChartsManager({ documentId, sources, onFullscreen, sheetSpot }: {
  documentId: string; sources: SourceChoice[]; onFullscreen?: (chartId: string) => void;
  /** Workbook charts can be drawn on the sheet: the cell where a chart put there starts. */
  sheetSpot?: { sheetId: string; r: number; c: number };
}) {
  const t = useT();
  const charts = useCharts(documentId);
  const [opened, setOpened] = useState<string>();
  const [mode, setMode] = useState<{ kind: "new" } | { kind: "edit"; spec: ChartSpec } | null>(null);
  const qc = useQueryClient();
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["charts", documentId] });
    void qc.invalidateQueries({ queryKey: ["chart-data"] });
  };
  return (
    <div>
      {mode ? (
        <ChartBuilder documentId={documentId} sources={sources} initial={mode.kind === "edit" ? mode.spec : undefined}
          onSaved={(id) => { setMode(null); setOpened(id); refresh(); }} onCancel={() => setMode(null)} />
      ) : sources.length > 0 ? (
        <Button variant="primary" onClick={() => setMode({ kind: "new" })}>{t("charts.new")}</Button>
      ) : (
        <p className="muted">{t("charts.needRange")}</p>
      )}
      {charts.isError ? <p role="alert">{t("charts.loadError")}</p> : null}
      {charts.data?.length === 0 && !mode ? <EmptyState icon="charts" title={t("charts.none")} hint={t("empty.chartsHint")} /> : null}
      <ul className="op-list">
        {(charts.data ?? []).map((c) => (
          <li key={c.id} className="op-item">
            <button type="button" className="link-btn" aria-expanded={opened === c.id}
              onClick={() => setOpened(opened === c.id ? undefined : c.id)}>
              <strong>{c.title || t("charts.untitled")}</strong> <span className="muted">{t(`charts.type.${c.type}` as MessageKey)}</span>
            </button>
            {onFullscreen && c.id ? <Button onClick={() => onFullscreen(c.id!)}>{t("charts.fullscreen")}</Button> : null}
            {sheetSpot && c.id ? (
              <Button onClick={() => {
                const placement = c.placement ? null : { sheet_id: sheetSpot.sheetId, r: sheetSpot.r, c: sheetSpot.c, dx: 0, dy: 0, w: 480, h: 300 };
                void updateChart(c.id!, { ...c, placement }).then(refresh);
              }}>{c.placement ? t("sheetobj.removeFromSheet") : t("sheetobj.putOnSheet")}</Button>
            ) : null}
            {opened === c.id && !mode ? <OneChart spec={c} onEdit={() => setMode({ kind: "edit", spec: c })} onDeleted={refresh} /> : null}
          </li>
        ))}
      </ul>
    </div>
  );
}

function OneChart({ spec, onEdit, onDeleted }: { spec: ChartSpec; onEdit: () => void; onDeleted: () => void }) {
  const t = useT();
  const data = useChartData(spec.id);
  return (
    <div>
      {data.isPending ? <p className="muted">{t("charts.loading")}</p> : null}
      {data.isError ? <p role="alert">{t(errorKey(data.error))}</p> : null}
      {data.data ? <ChartView spec={spec} data={data.data} /> : null}
      <div className="panel-actions">
        <Button onClick={onEdit}>{t("charts.edit")}</Button>
        <Button variant="danger" onClick={() => spec.id && void deleteChart(spec.id).then(onDeleted)}>{t("charts.delete")}</Button>
      </div>
    </div>
  );
}
