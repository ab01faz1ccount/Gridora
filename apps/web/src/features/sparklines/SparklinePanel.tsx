// Sparklines: pick the numbers on the sheet (one row or one column), say which cell shows the small chart.
import { useState } from "react";
import { errorKey } from "@/api/errors";
import { Button } from "@/components/Button";
import { columnLetters } from "@/grid/geometry";
import type { RangeBounds } from "@/grid/selection";
import { useT } from "@/i18n";
import { useUi } from "@/state/ui";
import { parseAddr } from "@/features/goalseek/GoalSeekPanel";
import { COLORS, lineOf, newSparkline, type SparkKind, type Sparkline } from "./sparkApi";

interface Props {
  bounds: RangeBounds;
  rtl: boolean;
  items: Sparkline[];
  save: (next: Sparkline[]) => Promise<void>;
  onClose: () => void;
}

const addr = (r: number, c: number) => `${columnLetters(c)}${r + 1}`;
const rangeText = (s: { r0: number; c0: number; r1: number; c1: number }) =>
  s.r0 === s.r1 && s.c0 === s.c1 ? addr(s.r0, s.c0) : `${addr(s.r0, s.c0)}:${addr(s.r1, s.c1)}`;

export function SparklinePanel({ bounds, rtl, items, save, onClose }: Props) {
  const t = useT();
  const push = useUi((s) => s.pushToast);
  const ok = lineOf(bounds) && (bounds.r1 - bounds.r0 + 1) * (bounds.c1 - bounds.c0 + 1) <= 500;
  const horizontal = bounds.r0 === bounds.r1;
  // by default the chart goes just after the numbers (before them in a right-to-left sheet)
  const dflt = horizontal ? addr(bounds.r0, rtl ? Math.max(0, bounds.c0 - 1) : bounds.c1 + 1) : addr(bounds.r1 + 1, bounds.c0);
  const [where, setWhere] = useState(dflt);
  const [kind, setKind] = useState<SparkKind>("line");
  const [color, setColor] = useState<string>(COLORS[0]);
  const cell = parseAddr(where);

  const run = async (next: Sparkline[], done: string) => {
    try {
      await save(next);
      push("info", t(done as never));
    } catch (e) {
      push("error", t(errorKey(e)));
    }
  };
  return (
    <section className="panel" aria-labelledby="spark-title">
      <header className="panel-head">
        <h2 id="spark-title">{t("spark.title")}</h2>
        <Button onClick={onClose} aria-label={t("shell.panelClose")}>{t("shell.panelClose")}</Button>
      </header>
      <p className="muted">{t("spark.help")}</p>
      <p>{ok ? t("spark.source", { range: rangeText({ r0: bounds.r0, c0: bounds.c0, r1: bounds.r1, c1: bounds.c1 }) }) : t("spark.notLine")}</p>
      <label className="field">{t("spark.where")}
        <input data-testid="spark-where" dir="ltr" value={where} aria-invalid={!cell} onChange={(e) => setWhere(e.target.value)} />
      </label>
      <label className="field">{t("spark.kind")}
        <select value={kind} onChange={(e) => setKind(e.target.value as SparkKind)}>
          <option value="line">{t("spark.line")}</option>
          <option value="column">{t("spark.column")}</option>
          <option value="winloss">{t("spark.winloss")}</option>
        </select>
      </label>
      <div className="field">
        <span>{t("spark.color")}</span>
        <div className="op-row">
          {COLORS.map((c) => (
            <button key={c} type="button" className="gv-textbox-swatch" style={{ background: c }} aria-label={c} aria-pressed={color === c} onClick={() => setColor(c)} />
          ))}
        </div>
      </div>
      <div className="op-row">
        <Button variant="primary" disabled={!ok || !cell}
          onClick={() => cell && void run([...items.filter((x) => !(x.r === cell.r && x.c === cell.c)),
            newSparkline({ r: cell.r, c: cell.c, r0: bounds.r0, c0: bounds.c0, r1: bounds.r1, c1: bounds.c1, kind, color })], "spark.added")}>
          {t("spark.add")}
        </Button>
      </div>
      {items.length > 0 ? (
        <>
          <h3>{t("spark.existing")}</h3>
          <ul className="plain-list">
            {items.map((s) => (
              <li key={s.id} className="op-row">
                <bdi>{t("spark.item", { cell: addr(s.r, s.c), range: rangeText(s) })}</bdi>
                <Button onClick={() => void run(items.filter((x) => x.id !== s.id), "spark.removed")}>{t("spark.remove")}</Button>
              </li>
            ))}
          </ul>
        </>
      ) : null}
    </section>
  );
}
