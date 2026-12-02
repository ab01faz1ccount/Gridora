// The drop-down of a filter arrow: a checklist of the column's values (rows that pass the other columns),
// a search box, and OK / Cancel. Only the engine knows the values; this just shows them and sends back the choice.
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/api/client";
import { Button } from "@/components/Button";
import { useT } from "@/i18n";
import { columnLetters } from "@/grid/geometry";

export interface FilterEntry {
  key: string;
  label: string;
  kind: string;
  count: number;
  selected: boolean;
}
interface Values {
  entries: FilterEntry[];
  truncated: boolean;
}
export interface Criterion {
  keys: [string, string][];
  exclude: boolean;
}
export interface FilterSpec {
  range: { r0: number; c0: number; r1: number; c1: number };
  columns: Record<string, Criterion>;
  locked?: boolean;
}

/** The criterion for a choice: null = every value (no filter on the column). */
export function criterionFor(entries: readonly FilterEntry[], picked: ReadonlySet<string>, truncated: boolean): Criterion | null {
  if (!truncated && entries.every((e) => picked.has(e.key))) return null;
  return { keys: entries.filter((e) => picked.has(e.key)).map((e) => [e.key, e.label]), exclude: false };
}

const LATIN = (ch: string): string => String("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩".indexOf(ch) % 10);
const collator = new Intl.Collator(undefined, { numeric: true, sensitivity: "base" });
/** Values in natural order (1, 2, 10, 100, not 1, 10, 100, 2); Persian digits count as digits; blanks last. */
export function sortEntries<T extends { key: string; label: string }>(entries: readonly T[]): T[] {
  const norm = (s: string) => s.replace(/[۰-۹٠-٩]/g, LATIN);
  const rank = (e: T) => (e.key === "b" ? 1 : 0);
  return [...entries].sort((a, b) => rank(a) - rank(b) || collator.compare(norm(a.label), norm(b.label)));
}

interface Props {
  workbookId: string;
  sheetId: string;
  col: number;
  anchor: DOMRect;
  filtered: boolean;
  onApply: (c: Criterion | null) => void;
  onClose: () => void;
}

export function FilterMenu({ workbookId, sheetId, col, anchor, filtered, onApply, onClose }: Props) {
  const t = useT();
  const [q, setQ] = useState("");
  const [data, setData] = useState<Values | null>(null);
  const [failed, setFailed] = useState(false);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let live = true;
    const timer = setTimeout(() => {
      api.get<Values>(`/workbooks/${workbookId}/sheets/${sheetId}/filter/values`, { query: { col: String(col), q } })
        .then((v) => {
          if (!live) return;
          setData(v);
          setFailed(false);
          setPicked((prev) => (q === "" ? new Set(v.entries.filter((e) => e.selected).map((e) => e.key)) : prev));
        })
        .catch(() => live && setFailed(true));
    }, q ? 200 : 0);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [workbookId, sheetId, col, q]);

  useEffect(() => {
    const down = (e: PointerEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) onClose();
    };
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("pointerdown", down);
    window.addEventListener("keydown", key);
    return () => {
      window.removeEventListener("pointerdown", down);
      window.removeEventListener("keydown", key);
    };
  }, [onClose]);

  const entries = useMemo(() => sortEntries(data?.entries ?? []), [data]);
  const allShown = useMemo(() => entries.length > 0 && entries.every((e) => picked.has(e.key)), [entries, picked]);
  const toggle = (k: string) =>
    setPicked((p) => {
      const n = new Set(p);
      if (n.has(k)) n.delete(k);
      else n.add(k);
      return n;
    });
  const toggleAll = () =>
    setPicked((p) => {
      const n = new Set(p);
      for (const e of entries) {
        if (allShown) n.delete(e.key);
        else n.add(e.key);
      }
      return n;
    });
  const left = Math.max(8, Math.min(anchor.left, window.innerWidth - 268));
  return (
    <div ref={ref} className="wbs-filter-menu" role="dialog" aria-label={t("filter.title", { name: columnLetters(col) })}
      style={{ top: anchor.bottom + 4, left }}>
      <input type="search" className="wbs-filter-search" value={q} placeholder={t("filter.search")}
        aria-label={t("filter.search")} autoFocus onChange={(e) => setQ(e.target.value)} />
      {failed ? <p role="alert">{t("filter.failed")}</p> : null}
      {!data && !failed ? <p className="muted">{t("filter.loading")}</p> : null}
      {data ? (
        <ul className="wbs-filter-list">
          {entries.length > 0 ? (
            <li><label className="check"><input type="checkbox" checked={allShown} onChange={toggleAll} />{t("filter.selectAll")}</label></li>
          ) : <li className="muted">{t("filter.none")}</li>}
          {entries.map((e) => (
            <li key={e.key}>
              <label className="check">
                <input type="checkbox" checked={picked.has(e.key)} onChange={() => toggle(e.key)} />
                <bdi>{e.key === "b" ? t("filter.blanks") : e.label}</bdi>
                <span className="muted wbs-filter-count">{e.count}</span>
              </label>
            </li>
          ))}
        </ul>
      ) : null}
      {data?.truncated ? <p className="muted">{t("filter.truncated")}</p> : null}
      <div className="panel-actions">
        <Button disabled={!data}
          onClick={() => data && onApply(criterionFor(entries, picked, data.truncated))}>{t("filter.ok")}</Button>
        <Button onClick={onClose}>{t("filter.cancel")}</Button>
        {filtered ? <Button onClick={() => onApply(null)}>{t("filter.clearColumn")}</Button> : null}
      </div>
    </div>
  );
}
