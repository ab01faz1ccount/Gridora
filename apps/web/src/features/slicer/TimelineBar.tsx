// Timeline: a strip of Jalali months (or years) for a date column. Clicking a month filters the table to the dates in
// it; Shift-click picks a range, Ctrl-click adds or removes one. It is the same filter as the header arrow.
import { Icon } from "@/components/Icon";
import { useEffect, useRef, useState } from "react";
import { api } from "@/api/client";
import { Button } from "@/components/Button";
import { columnLetters } from "@/grid/geometry";
import { useT, type MessageKey } from "@/i18n";
import { localizeDigits } from "@/features/charts/chartLayout";
import { usePrefs } from "@/state/prefs";
import type { Criterion, FilterEntry } from "@/features/workbook/FilterMenu";
import { afterPeriodClick, chosenPeriods, periodsOf, type ClickMode, type Level } from "./timelinePick";

interface Values { entries: FilterEntry[]; truncated: boolean }

interface CardProps {
  workbookId: string;
  sheetId: string;
  col: number;
  title: string;
  version: string;
  onApply: (c: number, crit: Criterion | null) => void;
  onRemove: (c: number) => void;
}

function Card({ workbookId, sheetId, col, title, version, onApply, onRemove }: CardProps) {
  const t = useT();
  const digits = usePrefs((s) => s.digits);
  const [data, setData] = useState<Values | null>(null);
  const [level, setLevel] = useState<Level>("month");
  const anchor = useRef<number | null>(null);
  useEffect(() => {
    let live = true;
    api.get<Values>(`/workbooks/${workbookId}/sheets/${sheetId}/filter/values`, { query: { col: String(col), limit: "1000" } })
      .then((v) => live && setData(v)).catch(() => live && setData(null));
    return () => { live = false; };
  }, [workbookId, sheetId, col, version]);
  if (!data) return null;
  const periods = periodsOf(data.entries, level);
  const name = title || columnLetters(col);
  if (periods.length === 0) {
    return (
      <section className="gv-slicer gv-timeline" aria-label={t("timeline.card", { name })} data-timeline-col={col}>
        <header><strong>{name}</strong><Button onClick={() => onRemove(col)} aria-label={t("slicer.remove")}><Icon name="close" /></Button></header>
        <p className="muted">{t("timeline.nodates")}</p>
      </section>
    );
  }
  const chosen = chosenPeriods(periods, data.entries);
  const filtered = !data.entries.every((e) => e.selected);
  const click = (id: number, e: React.MouseEvent) => {
    const mode: ClickMode = e.shiftKey ? "range" : e.ctrlKey || e.metaKey ? "toggle" : "one";
    const r = afterPeriodClick(periods, data.entries, chosen, id, mode, anchor.current, data.truncated);
    anchor.current = mode === "toggle" && !r.ids.has(id) ? anchor.current : id;
    onApply(col, r.crit);
  };
  return (
    <section className="gv-slicer gv-timeline" aria-label={t("timeline.card", { name })} data-timeline-col={col}>
      <header>
        <strong>{name}</strong>
        <span className="op-row">
          <Button onClick={() => { anchor.current = null; setLevel(level === "month" ? "year" : "month"); }} aria-pressed={level === "year"}>
            {t(level === "month" ? "timeline.byYear" : "timeline.byMonth")}
          </Button>
          <Button disabled={!filtered} onClick={() => onApply(col, null)} aria-label={t("slicer.clear")}>{t("slicer.clear")}</Button>
          <Button onClick={() => onRemove(col)} aria-label={t("slicer.remove")}><Icon name="close" /></Button>
        </span>
      </header>
      <div className="gv-timeline-strip" role="group">
        {periods.map((p, i) => {
          const newYear = level === "month" && (i === 0 || periods[i - 1]!.y !== p.y);
          const label = level === "year" ? localizeDigits(String(p.y), digits) : t(`timeline.month.${p.m}` as MessageKey);
          return (
            <span key={p.id} className="gv-timeline-cell">
              {newYear ? <span className="gv-timeline-year">{localizeDigits(String(p.y), digits)}</span> : null}
              <button type="button" className="gv-slicer-chip" aria-pressed={chosen.has(p.id)} disabled={p.count === 0}
                data-dim={filtered && !chosen.has(p.id) ? "1" : undefined} title={localizeDigits(String(p.count), digits)}
                onClick={(e) => click(p.id, e)}>
                {label}
              </button>
            </span>
          );
        })}
      </div>
      <p className="muted">{t(data.truncated ? "timeline.truncated" : "timeline.hint")}</p>
    </section>
  );
}

interface BarProps {
  workbookId: string;
  sheetId: string;
  cols: number[];
  titleOf: (c: number) => string;
  version: string;
  onApply: (c: number, crit: Criterion | null) => void;
  onRemove: (c: number) => void;
}

export function TimelineBar({ cols, titleOf, ...rest }: BarProps) {
  if (cols.length === 0) return null;
  return (
    <div className="gv-slicer-bar">
      {cols.map((c) => <Card key={c} col={c} title={titleOf(c)} {...rest} />)}
    </div>
  );
}
