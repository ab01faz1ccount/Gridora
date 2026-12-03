// A chart on its own page: bigger and clearer than in the popup, with its settings next to it.
// The numbers come from the server; saving the settings replaces the chart's spec.
import type { ChartSpec } from "@contracts";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { errorKey } from "@/api/errors";
import { deleteChart, updateChart, useChart, useChartData } from "@/api/panels";
import { navigate } from "@/app/router";
import { Button } from "@/components/Button";
import { useT } from "@/i18n";
import { formatNumber } from "@/i18n/format";
import { usePrefs } from "@/state/prefs";
import { useUi } from "@/state/ui";
import { ChartView } from "./ChartView";
import { VARIANT_IDS, variantOf, withVariant, type VariantId } from "./variants";

export function ChartPage({ workbookId, chartId }: { workbookId: string; chartId: string }) {
  const t = useT();
  const chart = useChart(workbookId, chartId);
  const spec = chart.data;
  if (chart.isPending) return <p>{t("common.loading")}</p>;
  if (chart.isError || !spec) {
    return (
      <div role="alert">
        <p>{t("chartPage.notFound")}</p>
        <Button onClick={() => navigate(`/workbooks/${workbookId}`)}>{t("chartPage.back")}</Button>
      </div>
    );
  }
  // keyed by the saved spec: after a save the form starts again from what the server now holds
  return <ChartEditor key={JSON.stringify(spec)} workbookId={workbookId} chartId={chartId} spec={spec} />;
}

function ChartEditor({ workbookId, chartId, spec }: { workbookId: string; chartId: string; spec: ChartSpec }) {
  const t = useT();
  const digits = usePrefs((s) => s.digits);
  const qc = useQueryClient();
  const push = useUi((s) => s.pushToast);
  const data = useChartData(chartId);
  const [title, setTitle] = useState(spec.title ?? "");
  const [look, setLook] = useState<VariantId | null>(variantOf(spec));
  const [values, setValues] = useState(spec.options.labels === "value");
  const [legend, setLegend] = useState(spec.options.legend !== false);
  const [saving, setSaving] = useState(false);
  const back = () => navigate(`/workbooks/${workbookId}`);
  const shape = look ? withVariant(spec, look) : { type: spec.type, options: spec.options };
  const current: ChartSpec = {
    ...spec, title: title || undefined, type: shape.type,
    options: { ...shape.options, legend, labels: values ? "value" : "none" },
  };

  function save() {
    setSaving(true);
    updateChart(chartId, current).then(
      () => {
        setSaving(false);
        push("info", t("chartPage.saved"));
        void qc.invalidateQueries({ queryKey: ["chart", chartId] });
        void qc.invalidateQueries({ queryKey: ["chart-data", chartId] });
        void qc.invalidateQueries({ queryKey: ["charts", workbookId] });
      },
      (e: unknown) => {
        setSaving(false);
        push("error", t(errorKey(e)));
      },
    );
  }

  return (
    <section className="chart-page" aria-labelledby="chart-page-title">
      <div className="wb-bar">
        <Button onClick={back}>{t("chartPage.back")}</Button>
        <h1 id="chart-page-title"><bdi>{spec.title || t("charts.untitled")}</bdi></h1>
      </div>
      <div className="chart-page-body">
        <div className="chart-big card">
          {data.isPending ? <p className="muted">{t("charts.loading")}</p> : null}
          {data.isError ? <p role="alert">{t(errorKey(data.error))}</p> : null}
          {data.data ? <ChartView spec={current} data={data.data} /> : null}
        </div>
        <form className="card chart-settings" aria-label={t("chartPage.settings")} onSubmit={(e) => { e.preventDefault(); save(); }}>
          <h2>{t("chartPage.settings")}</h2>
          <label className="field">{t("charts.titleField")}
            <input value={title} onChange={(e) => setTitle(e.target.value)} dir="auto" />
          </label>
          {look ? (
            <label className="field">{t("charts.kind")}
              <select value={look} onChange={(e) => setLook(e.target.value as VariantId)}>
                {VARIANT_IDS.map((k) => <option key={k} value={k}>{t(`charts.look.${k}` as "charts.look.bar")}</option>)}
              </select>
            </label>
          ) : null}
          <label className="check"><input type="checkbox" checked={values} onChange={(e) => setValues(e.target.checked)} /> {t("charts.valueLabels")}</label>
          <label className="check"><input type="checkbox" checked={legend} onChange={(e) => setLegend(e.target.checked)} /> {t("chartPage.legend")}</label>
          <div className="panel-actions">
            <Button type="submit" variant="primary" disabled={saving}>{t("chartPage.save")}</Button>
            <Button variant="danger" onClick={() => void deleteChart(chartId).then(() => { void qc.invalidateQueries({ queryKey: ["charts", workbookId] }); back(); })}>
              {t("charts.delete")}
            </Button>
          </div>
        </form>
      </div>
      {data.data ? (
        <section aria-labelledby="chart-data-title">
          <h2 id="chart-data-title">{t("chartPage.data")}</h2>
          <div className="mini-table-wrap">
            <table className="mini-table">
              <thead>
                <tr><th />{data.data.series.map((s) => <th key={s.name}><bdi>{s.name}</bdi></th>)}</tr>
              </thead>
              <tbody>
                {data.data.categories.map((c, i) => (
                  <tr key={i}>
                    <th scope="row"><bdi>{String(data.data.labels?.[i] ?? c)}</bdi></th>
                    {data.data.series.map((s) => <td key={s.name}>{s.values[i] == null ? "—" : formatNumber(s.values[i], digits, 6)}</td>)}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}
    </section>
  );
}
