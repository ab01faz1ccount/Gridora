// Print the chart of the full-screen page: paper, direction and margin, then only the chart goes to the printer.
import { useState } from "react";
import { Button } from "@/components/Button";
import { useT } from "@/i18n";
import { PAPER_MM, type Paper } from "@/features/print/pageSetup";
import { printElement } from "@/features/print/printFrame";

export function ChartPrint() {
  const t = useT();
  const [paper, setPaper] = useState<Paper>("A4");
  const [orientation, setOrientation] = useState<"portrait" | "landscape">("landscape");
  const [margin, setMargin] = useState(12);
  const go = () => printElement(".chart-big", `@page { size: ${paper} ${orientation}; margin: ${margin}mm; }`);
  return (
    <div className="op-row chart-print" role="group" aria-label={t("chartPrint.button")}>
      <select aria-label={t("print.paper")} value={paper} onChange={(e) => setPaper(e.target.value as Paper)}>
        {(Object.keys(PAPER_MM) as Paper[]).map((p) => <option key={p} value={p}>{p}</option>)}
      </select>
      <select aria-label={t("print.orientation")} value={orientation} onChange={(e) => setOrientation(e.target.value as "portrait" | "landscape")}>
        <option value="landscape">{t("print.orientation.landscape")}</option>
        <option value="portrait">{t("print.orientation.portrait")}</option>
      </select>
      <label>{t("print.margin")} <input type="number" min={0} max={40} value={margin} style={{ inlineSize: "4.5em" }}
        onChange={(e) => setMargin(Math.min(40, Math.max(0, Number(e.target.value) || 0)))} /></label>
      <Button onClick={go}>{t("chartPrint.button")}</Button>
    </div>
  );
}
