// A chart on its own page: bigger and clearer than in the popup, with its settings next to it.
// The numbers come from the server; saving the settings replaces the chart's spec.
import type { ChartSpec } from "@contracts";
import { useQueryClient } from "@tanstack/react-query";
import { deleteChart, useChart, useChartData } from "@/api/panels";
import { navigate } from "@/app/router";
import { Button } from "@/components/Button";
import { useT } from "@/i18n";
import { formatNumber } from "@/i18n/format";
import { usePrefs } from "@/state/prefs";
import { useUi } from "@/state/ui";
import { ChartBuilder } from "./ChartBuilder";
import { ChartPrint } from "./ChartPrint";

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
  const back = () => navigate(`/workbooks/${workbookId}`);
  const sources = [{ id: "saved", label: "", source: spec.source }];

  function saved() {
    push("info", t("chartPage.saved"));
    void qc.invalidateQueries({ queryKey: ["chart", chartId] });
    void qc.invalidateQueries({ queryKey: ["chart-data", chartId] });
    void qc.invalidateQueries({ queryKey: ["charts", workbookId] });
  }

  return (
    <section className="chart-page" aria-labelledby="chart-page-title">
      <div className="wb-bar">
        <Button onClick={back}>{t("chartPage.back")}</Button>
        <h1 id="chart-page-title"><bdi>{spec.title || t("charts.untitled")}</bdi></h1>
      </div>
      <ChartPrint />
      {/* the same builder as in the popup, laid out as page: big live chart + the options of this chart type */}
      <ChartBuilder page documentId={workbookId} sources={sources} initial={spec} onSaved={saved} onCancel={back}
        extraActions={(
          <Button variant="danger" onClick={() => void deleteChart(chartId).then(() => { void qc.invalidateQueries({ queryKey: ["charts", workbookId] }); back(); })}>
            {t("charts.delete")}
          </Button>
        )} />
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
