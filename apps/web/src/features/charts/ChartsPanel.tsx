// Charts of a workbook (docs/UX_SPEC.md F7): make one from the selected range (first row = headers),
// see it, delete it. The server computes the numbers; the browser only draws them.
import { SCHEMA_VERSION, type ChartSpec, type SheetMeta } from "@contracts";
import { useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { errorKey } from "@/api/errors";
import { createChart, deleteChart, useChartData, useCharts } from "@/api/panels";
import { navigate } from "@/app/router";
import { Button } from "@/components/Button";
import { PanelModal } from "@/components/PanelModal";
import type { BlockCache } from "@/grid/block-cache";
import { columnLetters } from "@/grid/geometry";
import type { RangeBounds } from "@/grid/selection";
import { cellRaw } from "@/grid/summary";
import { useT } from "@/i18n";
import { variantOf } from "./variants";
import { ChartView } from "./ChartView";
import { VARIANT_IDS, withVariant, type VariantId } from "./variants";

export function ChartsPanel({ workbookId, sheet, bounds, cache, onClose }: {
  workbookId: string; sheet: SheetMeta; bounds: RangeBounds; cache: BlockCache; onClose: () => void;
}) {
  const t = useT();
  const charts = useCharts(workbookId);
  const [opened, setOpened] = useState<string>();
  const [making, setMaking] = useState(false);
  const [listOpen, setListOpen] = useState(false);
  const qc = useQueryClient();
  const refresh = () => void qc.invalidateQueries({ queryKey: ["charts", workbookId] });
  const count = charts.data?.length ?? 0;
  const list = (
    <div>
      <h2>{t("charts.created")}</h2>
      {charts.isError ? <p role="alert">{t("charts.loadError")}</p> : null}
      {count === 0 ? <p className="muted">{t("charts.none")}</p> : null}
      <ul className="op-list">
        {(charts.data ?? []).map((c) => (
          <li key={c.id} className="op-item">
            <div className="chart-row">
              <button type="button" className="link-btn" aria-expanded={opened === c.id}
                onClick={() => setOpened(opened === c.id ? undefined : c.id)}>
                <strong>{c.title || t("charts.untitled")}</strong> <span className="muted">{t(`charts.look.${variantOf(c)}` as "charts.look.bar")}</span>
              </button>
              {c.id ? (
                <Button onClick={() => navigate(`/workbooks/${workbookId}/charts/${c.id}`)}>{t("charts.fullscreen")}</Button>
              ) : null}
            </div>
            {opened === c.id ? <OneChart spec={c} onDeleted={refresh} /> : null}
          </li>
        ))}
      </ul>
    </div>
  );
  return (
    <PanelModal label={t("charts.title")} belowLabel={t("charts.created")} onClose={onClose} below={listOpen ? list : undefined}>
      <section className="panel" aria-labelledby="charts-title">
        <header className="panel-head">
          <h2 id="charts-title">{t("charts.title")}</h2>
          <Button onClick={onClose} aria-label={t("shell.panelClose")}>{t("shell.panelClose")}</Button>
        </header>
        {making ? (
          <NewChart workbookId={workbookId} sheet={sheet} bounds={bounds} cache={cache}
            onDone={(id) => { setMaking(false); setOpened(id); setListOpen(true); refresh(); }} onCancel={() => setMaking(false)} />
        ) : (
          <div className="panel-actions">
            <Button variant="primary" onClick={() => setMaking(true)}>{t("charts.new")}</Button>
            <Button onClick={() => setListOpen(!listOpen)} aria-expanded={listOpen}>
              {t("charts.created")}{count > 0 ? ` (${count})` : ""}
            </Button>
          </div>
        )}
      </section>
    </PanelModal>
  );
}

function OneChart({ spec, onDeleted }: { spec: ChartSpec; onDeleted: () => void }) {
  const t = useT();
  const data = useChartData(spec.id);
  return (
    <div>
      {data.isPending ? <p className="muted">{t("charts.loading")}</p> : null}
      {data.isError ? <p role="alert">{t(errorKey(data.error))}</p> : null}
      {data.data ? <ChartView spec={spec} data={data.data} /> : null}
      <Button variant="danger" onClick={() => spec.id && void deleteChart(spec.id).then(onDeleted)}>{t("charts.delete")}</Button>
    </div>
  );
}

function NewChart({ workbookId, sheet, bounds, cache, onDone, onCancel }: {
  workbookId: string; sheet: SheetMeta; bounds: RangeBounds; cache: BlockCache; onDone: (id: string | undefined) => void; onCancel: () => void;
}) {
  const t = useT();
  // clicking a column header selects a million rows; only the rows the sheet really has belong in the chart
  const last = Math.max(bounds.r0, Math.min(bounds.r1, sheet.row_count - 1));
  const cols = useMemo(
    () => Array.from({ length: bounds.c1 - bounds.c0 + 1 }, (_, i) => {
      const raw = cellRaw(cache.getCell(bounds.r0, bounds.c0 + i).cell).trim();
      return { index: i, name: raw || columnLetters(bounds.c0 + i) };
    }),
    [bounds, cache],
  );
  const usable = last > bounds.r0 && cols.length >= 2;
  const [look, setLook] = useState<VariantId>("bar");
  const [values, setValues] = useState(false);
  const [title, setTitle] = useState("");
  const [cat, setCat] = useState(0);
  const [vals, setVals] = useState<number[]>(() => cols.slice(1).map((c) => c.index));
  const [problem, setProblem] = useState<string | null>(null);
  if (!usable) {
    return (
      <div>
        <p className="muted">{t("charts.needRange")}</p>
        <Button onClick={onCancel}>{t("common.cancel")}</Button>
      </div>
    );
  }
  const toggle = (i: number) => setVals((v) => (v.includes(i) ? v.filter((x) => x !== i) : [...v, i].sort()));
  const make = () => {
    const shape = withVariant({ type: "bar", options: { legend: true, stacked: false, labels: values ? "value" : "none" } }, look);
    const spec: ChartSpec = {
      schema_version: SCHEMA_VERSION, document_id: workbookId, type: shape.type, title: title || undefined,
      source: { kind: "sheet_range", range: { sheet_id: sheet.id, r0: bounds.r0, c0: bounds.c0, r1: last, c1: bounds.c1 } },
      series: vals.filter((i) => i !== cat).map((i) => ({ name: cols[i]!.name, value_col: i, category_col: cat })),
      options: shape.options,
    };
    createChart(workbookId, spec).then((c) => onDone(c.id), (e: unknown) => setProblem(t(errorKey(e))));
  };
  return (
    <form className="panel" onSubmit={(e) => { e.preventDefault(); make(); }}>
      <label className="field">{t("charts.kind")}
        <select value={look} onChange={(e) => setLook(e.target.value as VariantId)}>
          {VARIANT_IDS.map((k) => <option key={k} value={k}>{t(`charts.look.${k}` as "charts.look.bar")}</option>)}
        </select>
      </label>
      <label className="field">{t("charts.titleField")}
        <input value={title} onChange={(e) => setTitle(e.target.value)} dir="auto" />
      </label>
      <label className="field">{t("charts.categories")}
        <select value={cat} onChange={(e) => setCat(Number(e.target.value))}>
          {cols.map((c) => <option key={c.index} value={c.index}>{c.name}</option>)}
        </select>
      </label>
      <fieldset className="field">
        <legend>{t("charts.values")}</legend>
        {cols.filter((c) => c.index !== cat).map((c) => (
          <label key={c.index} className="check">
            <input type="checkbox" checked={vals.includes(c.index)} onChange={() => toggle(c.index)} /> <bdi>{c.name}</bdi>
          </label>
        ))}
      </fieldset>
      <label className="check"><input type="checkbox" checked={values} onChange={(e) => setValues(e.target.checked)} /> {t("charts.valueLabels")}</label>
      {problem ? <p role="alert">{problem}</p> : null}
      <div className="panel-actions">
        <Button type="submit" variant="primary" disabled={vals.filter((i) => i !== cat).length === 0}>{t("charts.create")}</Button>
        <Button onClick={onCancel}>{t("common.cancel")}</Button>
      </div>
    </form>
  );
}
