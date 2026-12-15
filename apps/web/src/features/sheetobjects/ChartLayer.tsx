// Charts and pivot tables drawn over the cells of a sheet. Charts of the opened Excel file are shown as the file draws them
// (read only); our own charts that have a place on the sheet can be moved (by their title bar) and resized (by the corner).
import type { ChartData, ChartPlacement, ChartSpec, ExcelChart, ExcelPivot } from "@contracts";
import { useQuery } from "@tanstack/react-query";
import { useState, type PointerEvent as RPointerEvent } from "react";
import { api } from "@/api/client";
import { ChartView } from "@/features/charts/ChartView";
import { useT } from "@/i18n";
import { drawable, frameOf, viewOf, type Locate } from "./excelChart";

type Frame = { top: number; start: number; w: number; h: number };
const MIN_W = 120, MIN_H = 80;

interface Props {
  excel: ExcelChart[];
  mine: ChartSpec[];
  pivots: ExcelPivot[];
  rtl: boolean;
  locate: Locate;
  version: number;
  selected: string | null;
  onSelect: (id: string | null) => void;
  /** A right-click (or long touch) on a chart: the page opens its menu there. */
  onContext: (kind: "excel" | "mine", id: string, x: number, y: number, size: { w: number; h: number }) => void;
  onMove: (spec: ChartSpec, place: ChartPlacement) => void;
  onPivot: (p: ExcelPivot) => void;
}

export function ChartLayer({ excel, mine, pivots, rtl, locate, version, selected, onSelect, onContext, onMove, onPivot }: Props) {
  return (
    <>
      {pivots.map((p) => <PivotOutline key={p.id} pivot={p} locate={locate} onOpen={onPivot} />)}
      {excel.map((c) => (
        <ExcelFrame key={c.id} chart={c} frame={frameOf(c.anchor, locate)} on={selected === c.id}
          onSelect={onSelect} onContext={(x, y) => { const f = frameOf(c.anchor, locate); onContext("excel", c.id, x, y, { w: f.w, h: f.h }); }} />
      ))}
      {mine.map((s) => s.placement ? (
        <MineFrame key={s.id} spec={s} rtl={rtl} base={locate(s.placement.r, s.placement.c)} version={version} on={selected === s.id}
          onSelect={onSelect} onContext={(x, y) => s.id && onContext("mine", s.id, x, y, { w: s.placement?.w ?? 0, h: s.placement?.h ?? 0 })} onMove={onMove} />
      ) : null)}
    </>
  );
}

const place = (f: Frame): { top: number; insetInlineStart: number; inlineSize: number; blockSize: number } =>
  ({ top: f.top, insetInlineStart: f.start, inlineSize: f.w, blockSize: f.h });

function ExcelFrame({ chart, frame, on, onSelect, onContext }: {
  chart: ExcelChart; frame: Frame; on: boolean; onSelect: (id: string | null) => void; onContext: (x: number, y: number) => void;
}) {
  const t = useT();
  const view = drawable(chart) ? viewOf(chart) : null;
  const notes = chart.warnings.filter((w) => w !== "cached_values" || view);
  return (
    <div className={`gv-chartframe is-excel${on ? " is-selected" : ""}`} data-excel-chart={chart.id} style={place(frame)}
      role="group" aria-label={chart.title ?? chart.name ?? t("sheetobj.chart")}
      onPointerDown={(e) => { e.stopPropagation(); onSelect(chart.id); }}
      onContextMenu={(e) => { e.preventDefault(); onSelect(chart.id); onContext(e.clientX, e.clientY); }}>
      <div className="gv-chartbar"><span className="gv-chartbar-name">{chart.title ?? chart.name ?? t("sheetobj.chart")}</span>
        <span className="gv-chartbar-tag">{t("sheetobj.fromFile")}</span></div>
      <div className="gv-chartbody">
        {view ? <ChartView spec={view.spec} data={view.data} /> : <p className="muted gv-chartnote">{t("sheetobj.warn.unsupported_type")}</p>}
      </div>
      {notes.length > 0 && view ? <p className="gv-chartwarn muted">{notes.map((w) => t(`sheetobj.warn.${w}` as never)).join(" · ")}</p> : null}
    </div>
  );
}

function MineFrame({ spec, rtl, base, version, on, onSelect, onContext, onMove }: {
  spec: ChartSpec; rtl: boolean; base: { top: number; start: number }; version: number; on: boolean;
  onSelect: (id: string | null) => void; onContext: (x: number, y: number) => void; onMove: (s: ChartSpec, p: ChartPlacement) => void;
}) {
  const t = useT();
  const place0 = spec.placement as ChartPlacement;
  const data = useQuery({ queryKey: ["chart-data", spec.id, version], enabled: Boolean(spec.id), retry: false, placeholderData: (p) => p,
    queryFn: () => api.get<ChartData>(`/charts/${spec.id}/data`) });
  const [drag, setDrag] = useState<{ mode: "move" | "size"; x: number; y: number; p: ChartPlacement } | null>(null);
  const [live, setLive] = useState<ChartPlacement | null>(null);
  const sign = rtl ? -1 : 1;
  const p = live ?? place0;
  const down = (mode: "move" | "size") => (e: RPointerEvent) => {
    e.stopPropagation();
    if (spec.id) onSelect(spec.id);
    setDrag({ mode, x: e.clientX, y: e.clientY, p: place0 });
    (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
  };
  const move = (e: RPointerEvent) => {
    const d = drag;
    if (!d) return;
    const mx = (e.clientX - d.x) * sign, my = e.clientY - d.y;
    setLive(d.mode === "move" ? { ...d.p, dx: d.p.dx + mx, dy: d.p.dy + my }
      : { ...d.p, w: Math.max(MIN_W, d.p.w + mx), h: Math.max(MIN_H, d.p.h + my) });
  };
  const up = () => {
    if (drag && live) onMove(spec, { ...live, dx: Math.round(live.dx), dy: Math.round(live.dy), w: Math.round(live.w), h: Math.round(live.h) });
    setDrag(null);
    setLive(null);
  };
  return (
    <div className={`gv-chartframe is-mine${on ? " is-selected" : ""}`} data-chart={spec.id}
      style={place({ top: base.top + p.dy, start: base.start + p.dx, w: p.w, h: p.h })}
      role="group" aria-label={spec.title ?? t("sheetobj.chart")}
      onPointerDown={(e) => { e.stopPropagation(); if (spec.id) onSelect(spec.id); }}
      onContextMenu={(e) => { e.preventDefault(); if (spec.id) onSelect(spec.id); onContext(e.clientX, e.clientY); }}>
      <div className="gv-chartbar is-handle" onPointerDown={down("move")} onPointerMove={move} onPointerUp={up} title={t("sheetobj.dragHint")}>
        <span className="gv-chartbar-name">{spec.title ?? t("sheetobj.chart")}</span>
      </div>
      <div className="gv-chartbody">
        {data.data ? <ChartView spec={spec} data={data.data} /> : <p className="muted gv-chartnote">{data.isError ? t("charts.loadError") : t("charts.loading")}</p>}
      </div>
      <div className="gv-chart-grip" onPointerDown={down("size")} onPointerMove={move} onPointerUp={up} aria-hidden="true" />
    </div>
  );
}

function PivotOutline({ pivot, locate, onOpen }: { pivot: ExcelPivot; locate: Locate; onOpen: (p: ExcelPivot) => void }) {
  const t = useT();
  const a = locate(pivot.location.r0, pivot.location.c0), b = locate(pivot.location.r1 + 1, pivot.location.c1 + 1);
  return (
    <div className="gv-pivotframe" data-pivot={pivot.id} style={{ top: a.top, insetInlineStart: a.start, inlineSize: Math.max(8, b.start - a.start), blockSize: Math.max(8, b.top - a.top) }}>
      <button type="button" className="gv-pivottag" onPointerDown={(e) => e.stopPropagation()} onClick={() => onOpen(pivot)}
        aria-label={t("sheetobj.pivotOpen", { name: pivot.name })}>{t("sheetobj.pivot")}</button>
    </div>
  );
}
