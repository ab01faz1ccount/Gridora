// Goal Seek: "what number must this cell hold for that formula to give the result I want?" No formulas to write;
// the cells are picked on the sheet and the answer is applied as an ordinary edit.
import type { SheetMeta } from "@contracts";
import { useState } from "react";
import { errorKey } from "@/api/errors";
import { Button } from "@/components/Button";
import { columnLetters } from "@/grid/geometry";
import { useT } from "@/i18n";
import { formatNumber, normalizeNumericInput } from "@/i18n/format";
import { usePrefs } from "@/state/prefs";
import { useUi } from "@/state/ui";
import { goalSeek, type Cell0, type GoalSeekResult } from "./goalSeekApi";

interface Props {
  workbookId: string;
  sheet: SheetMeta;
  selected: Cell0;
  onApply: (r: number, c: number, text: string) => Promise<unknown>;
  onClose: () => void;
}

const addr = (p: Cell0) => `${columnLetters(p.c)}${p.r + 1}`;

/** "G2" (Latin or Persian digits, any case) -> cell; null when it is not an address. */
export function parseAddr(text: string): Cell0 | null {
  const m = /^\s*([A-Za-z]{1,3})\s*([0-9]+)\s*$/.exec(text.replace(/[۰-۹]/g, (d) => String(d.charCodeAt(0) - 0x6f0)).replace(/[٠-٩]/g, (d) => String(d.charCodeAt(0) - 0x660)));
  if (!m) return null;
  let c = 0;
  for (const ch of (m[1] as string).toUpperCase()) c = c * 26 + ch.charCodeAt(0) - 64;
  const r = Number(m[2]);
  return r >= 1 ? { r: r - 1, c: c - 1 } : null;
}

export function GoalSeekPanel({ workbookId, sheet, selected, onApply, onClose }: Props) {
  const t = useT();
  const digits = usePrefs((s) => s.digits);
  const push = useUi((s) => s.pushToast);
  const [targetText, setTargetText] = useState(addr(selected));
  const [changingText, setChangingText] = useState("");
  const target = parseAddr(targetText);
  const changing = parseAddr(changingText);
  const [goal, setGoal] = useState("");
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState<GoalSeekResult | null>(null);

  const goalNum = Number(normalizeNumericInput(goal));
  const ready = !!target && !!changing && goal.trim() !== "" && Number.isFinite(goalNum);
  const fmt = (n: number) => formatNumber(Number(n.toPrecision(10)), digits, 10);

  const run = async () => {
    if (!target || !changing) return;
    setBusy(true);
    setRes(null);
    try {
      setRes(await goalSeek(workbookId, sheet.id, target, goalNum, changing));
    } catch (e) {
      push("error", t(errorKey(e)));
    } finally {
      setBusy(false);
    }
  };
  const apply = async () => {
    if (!res || !changing) return;
    try {
      await onApply(changing.r, changing.c, String(Number(res.value.toPrecision(12))));
      push("info", t("goal.applied", { cell: addr(changing) }));
    } catch (e) {
      push("error", t(errorKey(e)));
    }
  };
  const cellField = (label: string, value: string, set: (v: string) => void, name: string) => (
    <label className="field">{label}
      <input data-testid={`goal-${name}`} dir="ltr" value={value} aria-invalid={value !== "" && !parseAddr(value)}
        onChange={(e) => { set(e.target.value); setRes(null); }} />
    </label>
  );

  return (
    <section className="panel" aria-labelledby="goal-title">
      <header className="panel-head">
        <h2 id="goal-title">{t("goal.title")}</h2>
        <Button onClick={onClose} aria-label={t("shell.panelClose")}>{t("shell.panelClose")}</Button>
      </header>
      <p className="muted">{t("goal.help")}</p>
      {cellField(t("goal.target"), targetText, setTargetText, "target")}
      <label className="field">{t("goal.goal")}
        <input inputMode="decimal" value={goal} onChange={(e) => { setGoal(e.target.value); setRes(null); }} />
      </label>
      {cellField(t("goal.changing"), changingText, setChangingText, "changing")}
      <div className="op-row">
        <Button variant="primary" onClick={() => void run()} disabled={!ready || busy}>{busy ? t("goal.busy") : t("goal.go")}</Button>
      </div>
      {res && changing ? (
        <div role="status" data-testid="goal-result">
          <p>{res.found
            ? t("goal.found", { cell: addr(changing), value: fmt(res.value), result: fmt(res.result) })
            : t("goal.notFound", { value: fmt(res.value), result: fmt(res.result) })}</p>
          {res.found ? <Button variant="primary" onClick={() => void apply()}>{t("goal.apply")}</Button> : null}
        </div>
      ) : null}
    </section>
  );
}
