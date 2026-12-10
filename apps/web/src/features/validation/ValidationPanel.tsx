/** Make the selected cells a drop-down list (or take the list away). One undoable step. */
import type { SheetMeta } from "@contracts";
import { useState } from "react";
import { Button } from "@/components/Button";
import type { RangeBounds } from "@/grid/selection";
import { cellAddress } from "@/features/explain/ExplainPanel";
import { useT } from "@/i18n";
import { listRuleAt } from "./rules";
import type { Validation } from "@contracts";

interface Props {
  sheet: SheetMeta; bounds: RangeBounds; rules: Validation[];
  onApply: (range: { r0: number; c0: number; r1: number; c1: number }, rule: Validation | null) => Promise<void>;
  onClose: () => void;
}

export function ValidationPanel({ sheet, bounds, rules, onApply, onClose }: Props) {
  const t = useT();
  const here = listRuleAt(rules, bounds.r0, bounds.c0);
  const [text, setText] = useState((here?.items ?? []).join("\n"));
  const [allowBlank, setAllowBlank] = useState(here?.allow_blank ?? true);
  const [message, setMessage] = useState(here?.error ?? "");
  const [busy, setBusy] = useState(false);
  // one per line, or separated by a comma (, ،) or semicolon (; ؛): typing "مرد، زن" just works
  const items = text.split(/[\r\n,،;؛]+/).map((x) => x.trim()).filter((x) => x !== "");
  const bad = items.some((x) => x.includes('"')) || items.join(",").length > 255 || items.length > 200;
  const range = { r0: bounds.r0, c0: bounds.c0, r1: bounds.r1, c1: bounds.c1 };
  const label = range.r0 === range.r1 && range.c0 === range.c1
    ? cellAddress(range.r0, range.c0) : `${cellAddress(range.r0, range.c0)}:${cellAddress(range.r1, range.c1)}`;
  const run = (rule: Validation | null) => {
    setBusy(true);
    onApply(range, rule).then(onClose, () => undefined).finally(() => setBusy(false));
  };
  const rule: Validation = {
    kind: "list", items, ranges: [{ sheet_id: sheet.id, ...range }], allow_blank: allowBlank, show_dropdown: true,
    show_error: true, error: message.trim() || null, error_style: "stop", editable: true,
  };
  return (
    <section className="panel" aria-labelledby="validation-title">
      <header className="panel-head">
        <h2 id="validation-title">{t("validation.title")}</h2>
        <Button onClick={onClose} aria-label={t("shell.panelClose")}>{t("shell.panelClose")}</Button>
      </header>
      <p className="muted">{t("validation.hint", { range: label })}</p>
      <label className="field">{t("validation.items")}
        <textarea rows={6} value={text} onChange={(e) => setText(e.target.value)} dir="auto" />
      </label>
      {bad ? <p role="alert">{t("validation.bad")}</p> : null}
      <label className="field"><input type="checkbox" checked={allowBlank} onChange={(e) => setAllowBlank(e.target.checked)} /> {t("validation.allowBlank")}</label>
      <label className="field">{t("validation.message")}
        <input type="text" value={message} onChange={(e) => setMessage(e.target.value)} dir="auto" placeholder={t("validation.messagePlaceholder")} />
      </label>
      <div className="op-row">
        <Button onClick={() => run(rule)} disabled={busy || bad || items.length === 0}>{t("validation.apply")}</Button>
        <Button onClick={() => run(null)} disabled={busy || !here}>{t("validation.remove")}</Button>
      </div>
      {here?.source ? <p className="muted">{t("validation.fromCells", { source: here.source })}</p> : null}
    </section>
  );
}
