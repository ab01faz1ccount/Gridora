/** Colour rules: put one on the selected cells (or take the rules off them). One undoable step each. */
import { EmptyState } from "@/components/Feedback";
import type { ConditionalFormat, SheetMeta } from "@contracts";
import { useState } from "react";
import { Button } from "@/components/Button";
import { cellAddress } from "@/features/explain/ExplainPanel";
import type { RangeBounds } from "@/grid/selection";
import { useT, type MessageKey } from "@/i18n";
import { buildRule, describe, emptyForm, KINDS, lookCss, PRESETS, validForm, type CondForm } from "./rules";

interface Props {
  sheet: SheetMeta; bounds: RangeBounds; rules: ConditionalFormat[];
  onApply: (range: { r0: number; c0: number; r1: number; c1: number }, rule: ConditionalFormat | null) => Promise<void>;
  onClose: () => void;
}

const label = (r: { r0: number; c0: number; r1: number; c1: number }) =>
  r.r0 === r.r1 && r.c0 === r.c1 ? cellAddress(r.r0, r.c0) : `${cellAddress(r.r0, r.c0)}:${cellAddress(r.r1, r.c1)}`;

export function CondFormatPanel({ sheet, bounds, rules, onApply, onClose }: Props) {
  const t = useT();
  const [form, setForm] = useState<CondForm>(emptyForm);
  const [busy, setBusy] = useState(false);
  const range = { r0: bounds.r0, c0: bounds.c0, r1: bounds.r1, c1: bounds.c1 };
  const set = (patch: Partial<CondForm>) => setForm((f) => ({ ...f, ...patch }));
  const run = (rule: ConditionalFormat | null) => {
    setBusy(true);
    onApply(range, rule).then(onClose, () => undefined).finally(() => setBusy(false));
  };
  const one = form.kind !== "duplicate" && form.kind !== "unique";
  const editable = rules.some((r) => r.editable !== false);
  return (
    <section className="panel" aria-labelledby="condformat-title">
      <header className="panel-head">
        <h2 id="condformat-title">{t("condformat.title")}</h2>
        <Button onClick={onClose} aria-label={t("shell.panelClose")}>{t("shell.panelClose")}</Button>
      </header>
      <p className="muted">{t("condformat.hint", { range: label(range) })}</p>
      <label className="field">{t("condformat.when")}
        <select value={form.kind} onChange={(e) => set({ kind: e.target.value as CondForm["kind"] })}>
          {KINDS.map((k) => <option key={k} value={k}>{t(`condformat.kind.${k}`)}</option>)}
        </select>
      </label>
      {one ? (
        <label className="field">{t(form.kind === "contains" ? "condformat.text" : "condformat.value")}
          <input type="text" value={form.v1} onChange={(e) => set({ v1: e.target.value })} dir="auto" />
        </label>
      ) : null}
      {form.kind === "between" ? (
        <label className="field">{t("condformat.value2")}
          <input type="text" value={form.v2} onChange={(e) => set({ v2: e.target.value })} dir="auto" />
        </label>
      ) : null}
      <label className="field">{t("condformat.look")}
        <select value={form.preset} onChange={(e) => set({ preset: e.target.value as CondForm["preset"] })}>
          {PRESETS.map((p) => <option key={p.key} value={p.key}>{t(`condformat.preset.${p.key}`)}</option>)}
        </select>
      </label>
      <label className="field"><input type="checkbox" checked={form.bold} onChange={(e) => set({ bold: e.target.checked })} /> {t("condformat.bold")}</label>
      <div className="op-row">
        <Button onClick={() => run(buildRule(form, range, sheet.id))} disabled={busy || !validForm(form)}>{t("condformat.apply")}</Button>
        <Button onClick={() => run(null)} disabled={busy || !editable}>{t("condformat.remove")}</Button>
      </div>
      <h3>{t("condformat.rules")}</h3>
      {rules.length === 0 ? <EmptyState icon="condformat" title={t("condformat.none")} hint={t("empty.condformatHint")} /> : (
        <ul className="condformat-rules">
          {rules.map((r, i) => {
            const d = describe(r);
            return (
              <li key={i}>
                <span className="condformat-swatch" style={lookCss(r)} aria-hidden="true">123</span>{" "}
                <bdi>{t(d.key as MessageKey, d.values)}</bdi>{" "}
                <span className="muted">{r.ranges.map(label).join(", ")}{r.editable === false ? ` · ${t("condformat.kept")}` : ""}</span>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
