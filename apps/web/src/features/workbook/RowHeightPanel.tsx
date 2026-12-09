/** Row height for the selected rows, in points; the keyboard way to what dragging a row border does. */
import { useState } from "react";
import { Button } from "@/components/Button";
import { useT } from "@/i18n";

export function RowHeightPanel({ first, last, current, onApply, onClose }: {
  first: number; last: number; current: number | undefined;
  onApply: (pt: number | null) => Promise<void>; onClose: () => void;
}) {
  const t = useT();
  const [value, setValue] = useState(current === undefined ? "" : String(current));
  const [busy, setBusy] = useState(false);
  const pt = Number(value.replace(/[۰-۹]/g, (d) => String(d.charCodeAt(0) - 0x06f0)));
  const valid = value.trim() !== "" && Number.isFinite(pt) && pt >= 4 && pt <= 409;
  const run = (v: number | null) => {
    setBusy(true);
    onApply(v).then(onClose, () => undefined).finally(() => setBusy(false));
  };
  const label = first === last ? String(first + 1) : `${first + 1}-${last + 1}`;
  return (
    <section className="panel" aria-labelledby="rowheight-title">
      <header className="panel-head">
        <h2 id="rowheight-title">{t("rowheight.title")}</h2>
        <Button onClick={onClose} aria-label={t("shell.panelClose")}>{t("shell.panelClose")}</Button>
      </header>
      <p className="muted">{t("rowheight.hint", { rows: label })}</p>
      <label className="field">{t("rowheight.points")}
        <input type="text" inputMode="decimal" value={value} onChange={(e) => setValue(e.target.value)} />
      </label>
      {!valid && value.trim() !== "" ? <p role="alert" className="muted">{t("rowheight.range")}</p> : null}
      <div className="op-row">
        <Button onClick={() => run(pt)} disabled={busy || !valid}>{t("rowheight.apply")}</Button>
        <Button onClick={() => run(null)} disabled={busy}>{t("rowheight.reset")}</Button>
      </div>
    </section>
  );
}
