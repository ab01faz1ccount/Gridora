// Slicers: buttons for the values of a filtered column. A click filters the table (the same filter as the header
// arrow); the buttons show how many rows each value has among the rows that pass the other columns.
import { Icon } from "@/components/Icon";
import { useEffect, useState } from "react";
import { api } from "@/api/client";
import { Button } from "@/components/Button";
import { columnLetters } from "@/grid/geometry";
import { useT } from "@/i18n";
import type { Criterion, FilterEntry } from "@/features/workbook/FilterMenu";
import { sortEntries } from "@/features/workbook/FilterMenu";
import { afterClick } from "./slicerPick";

interface Values { entries: FilterEntry[]; truncated: boolean }

interface CardProps {
  workbookId: string;
  sheetId: string;
  col: number;
  title: string;
  version: string; // changes when the filter does, so the buttons are fetched again
  onApply: (c: number, crit: Criterion | null) => void;
  onRemove: (c: number) => void;
}

function Card({ workbookId, sheetId, col, title, version, onApply, onRemove }: CardProps) {
  const t = useT();
  const [data, setData] = useState<Values | null>(null);
  useEffect(() => {
    let live = true;
    api.get<Values>(`/workbooks/${workbookId}/sheets/${sheetId}/filter/values`, { query: { col: String(col), limit: "200" } })
      .then((v) => live && setData(v)).catch(() => live && setData(null));
    return () => { live = false; };
  }, [workbookId, sheetId, col, version]);
  if (!data) return null;
  const entries = sortEntries(data.entries);
  const name = title || columnLetters(col);
  const chosen = new Set(entries.filter((x) => x.selected).map((x) => x.key));
  const filtered = !entries.every((x) => x.selected);
  return (
    <section className="gv-slicer" aria-label={t("slicer.card", { name })} data-slicer-col={col}>
      <header>
        <strong>{name}</strong>
        <span className="op-row">
          <Button disabled={!filtered} onClick={() => onApply(col, null)} aria-label={t("slicer.clear")}>{t("slicer.clear")}</Button>
          <Button onClick={() => onRemove(col)} aria-label={t("slicer.remove")}><Icon name="close" /></Button>
        </span>
      </header>
      <div className="gv-slicer-chips" role="group">
        {entries.map((x) => (
          <button key={x.key} type="button" className="gv-slicer-chip" aria-pressed={filtered && x.selected}
            data-dim={filtered && !x.selected ? "1" : undefined}
            onClick={(e) => onApply(col, afterClick(entries, chosen, x.key, e.ctrlKey || e.metaKey || e.shiftKey, data.truncated))}>
            {x.label === "" ? t("slicer.blank") : x.label}
          </button>
        ))}
      </div>
      {data.truncated ? <p className="muted">{t("slicer.truncated")}</p> : null}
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

export function SlicerBar({ cols, titleOf, ...rest }: BarProps) {
  if (cols.length === 0) return null;
  return (
    <div className="gv-slicer-bar">
      {cols.map((c) => <Card key={c} col={c} title={titleOf(c)} {...rest} />)}
    </div>
  );
}
