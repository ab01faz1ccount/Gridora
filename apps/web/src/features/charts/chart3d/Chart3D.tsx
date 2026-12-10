import { useCallback, useRef, useState } from "react";
import type { ChartData, ChartSpec } from "@contracts";
import { useT } from "@/i18n";
import { usePrefs } from "@/state/prefs";
import { formatNumber } from "@/i18n/format";
import type { Scene3D } from "./scene";
import type { Capability3D } from "./capability";

/** The 3D form of a chart. three.js is fetched only when this component first mounts (its own chunk);
 * any failure (load, context creation, GPU context loss) hands control back through `onFail` to the 2D chart. */
export function Chart3D({ spec, data, cap, onFail }: { spec: ChartSpec; data: ChartData; cap: Capability3D; onFail: () => void }) {
  const t = useT();
  const digits = usePrefs((s) => s.digits);
  const live = useRef<Scene3D | null>(null);
  const [tip, setTip] = useState<{ text: string; x: number; y: number } | null>(null);
  const attach = useCallback((el: HTMLDivElement | null) => {
    live.current?.dispose();
    live.current = null;
    if (!el) return;
    let cancelled = false;
    const palette = Array.from({ length: 8 }, (_, i) => getComputedStyle(el).getPropertyValue(`--chart-c${i + 1}`).trim() || "#888888");
    void import("./scene").then(({ mount3D }) => {
      if (cancelled) return;
      try {
        live.current = mount3D(el, spec, data, palette, { maxPixelRatio: cap.maxPixelRatio, fmt: (n) => formatNumber(n, digits, 2) },
          { onHover: (text, x, y) => setTip(text ? { text, x, y } : null), onLost: onFail });
      } catch { onFail(); }
    }).catch(onFail);
    return () => { cancelled = true; live.current?.dispose(); live.current = null; };
  }, [spec, data, cap.maxPixelRatio, digits, onFail]);
  return (
    <div className="chart3d" role="img" aria-label={spec.title ?? t("charts.view3d.label")}>
      <div ref={attach} className="chart3d-stage" />
      {tip ? <div className="chart3d-tip" style={{ insetInlineStart: tip.x + 12, top: tip.y + 12 }}>{tip.text}</div> : null}
      <p className="muted chart3d-hint">{t("charts.view3d.hint")}</p>
    </div>
  );
}
