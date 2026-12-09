/** Borders for the selected cells, like Excel's border menu: where (all, outline, one side ...), line and colour. */
import type { BorderChange, BorderLineStyle } from "@contracts";
import { useState } from "react";
import { Button } from "@/components/Button";
import { useT } from "@/i18n";

export const PRESETS = ["all", "outer", "inside", "top", "bottom", "left", "right", "none"] as const;
export const LINES: readonly BorderLineStyle[] = ["thin", "medium", "thick", "dashed", "dotted", "double", "hair"];
export const COLORS = [["auto", null], ["black", "#000000"], ["grey", "#7F7F7F"], ["red", "#C00000"], ["blue", "#1F4E78"], ["green", "#006100"]] as const;

export function BordersPanel({ onApply, onClose }: { onApply: (b: BorderChange) => Promise<void>; onClose: () => void }) {
  const t = useT();
  const [preset, setPreset] = useState<BorderChange["preset"]>("all");
  const [line, setLine] = useState<BorderLineStyle>("thin");
  const [color, setColor] = useState<string>("auto");
  const [busy, setBusy] = useState(false);
  const apply = () => {
    setBusy(true);
    const hex = COLORS.find(([k]) => k === color)?.[1] ?? null;
    onApply({ preset, style: line, color: hex }).then(onClose, () => undefined).finally(() => setBusy(false));
  };
  return (
    <section className="panel" aria-labelledby="borders-title">
      <header className="panel-head">
        <h2 id="borders-title">{t("borders.title")}</h2>
        <Button onClick={onClose} aria-label={t("shell.panelClose")}>{t("shell.panelClose")}</Button>
      </header>
      <p className="muted">{t("borders.hint")}</p>
      <label className="field">{t("borders.where")}
        <select value={preset} onChange={(e) => setPreset(e.target.value as BorderChange["preset"])}>
          {PRESETS.map((p) => <option key={p} value={p}>{t(`borders.preset.${p}`)}</option>)}
        </select>
      </label>
      {preset !== "none" ? (
        <>
          <label className="field">{t("borders.line")}
            <select value={line} onChange={(e) => setLine(e.target.value as BorderLineStyle)}>
              {LINES.map((l) => <option key={l} value={l}>{t(`borders.line.${l}`)}</option>)}
            </select>
          </label>
          <label className="field">{t("borders.color")}
            <select value={color} onChange={(e) => setColor(e.target.value)}>
              {COLORS.map(([k]) => <option key={k} value={k}>{t(`borders.color.${k}`)}</option>)}
            </select>
          </label>
        </>
      ) : null}
      <div className="op-row">
        <Button onClick={apply} disabled={busy}>{t("borders.apply")}</Button>
      </div>
    </section>
  );
}
