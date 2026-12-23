// Interactive pivot: pick the source range, drag fields into Rows / Columns / Values / Filters, and the result
// table is written into the sheet. Every field chip also has a "move to" menu, so nothing needs dragging.
import { Icon } from "@/components/Icon";
import { useEffect, useState } from "react";
import { errorKey } from "@/api/errors";
import { Button } from "@/components/Button";
import { columnLetters } from "@/grid/geometry";
import type { RangeBounds } from "@/grid/selection";
import { useT, type MessageKey } from "@/i18n";
import { useUi } from "@/state/ui";
import { parseAddr } from "@/features/goalseek/GoalSeekPanel";
import { parseSpan } from "@/features/sheetobjects/pivot";
import { newPivotId, type FieldInfo, type Fn, type Group, type Pivot } from "./pivotApi";

type Zone = "rows" | "cols" | "values" | "filters";
const ZONES: Zone[] = ["rows", "cols", "values", "filters"];
const FNS: Fn[] = ["sum", "avg", "count", "min", "max"];
const GROUPS: Exclude<Group, null>[] = ["year", "month", "yearmonth"];

interface Draft {
  id: string;
  src: string;
  out: string;
  rows: { field: number; group: Group }[];
  cols: { field: number; group: Group }[];
  values: { field: number; fn: Fn }[];
  filters: { field: number; keep: string[] | null }[]; // null = everything
  totalRows: boolean;
  totalCols: boolean;
  auto: boolean;
}

interface Props {
  bounds: RangeBounds;
  items: Pivot[];
  fieldsOf: (s: { r0: number; c0: number; r1: number; c1: number }) => Promise<FieldInfo[]>;
  build: (p: Pivot) => Promise<void>;
  remove: (id: string) => Promise<void>;
  onClose: () => void;
}

const addr = (r: number, c: number) => `${columnLetters(c)}${r + 1}`;
const span = (s: { r0: number; c0: number; r1: number; c1: number }) => `${addr(s.r0, s.c0)}:${addr(s.r1, s.c1)}`;

function fromPivot(p: Pivot): Draft {
  return {
    id: p.id, src: span(p), out: addr(p.out_r, p.out_c),
    rows: p.rows.map((x) => ({ field: x.field, group: x.group ?? null })),
    cols: p.cols.map((x) => ({ field: x.field, group: x.group ?? null })),
    values: p.values.map((x) => ({ ...x })),
    filters: p.filters.map((x) => ({ field: x.field, keep: x.keep })),
    totalRows: p.total_rows, totalCols: p.total_cols, auto: p.auto,
  };
}

export function PivotPanel({ bounds, items, fieldsOf, build, remove, onClose }: Props) {
  const t = useT();
  const push = useUi((s) => s.pushToast);
  const single = bounds.r0 === bounds.r1 && bounds.c0 === bounds.c1;
  const start: Draft = {
    id: newPivotId(),
    src: single ? "" : span(bounds),
    out: single ? "" : addr(bounds.r0, bounds.c1 + 2),
    rows: [], cols: [], values: [], filters: [], totalRows: true, totalCols: true, auto: true,
  };
  const [d, setD] = useState<Draft>(start);
  const [fields, setFields] = useState<FieldInfo[]>([]);
  const [busy, setBusy] = useState(false);
  const [drag, setDrag] = useState<number | null>(null);
  const spanOf = parseSpan(d.src);
  const outAt = parseAddr(d.out);

  const fail = (e: unknown) => push("error", t(errorKey(e)));
  const load = async (src: string, keep?: Draft) => {
    const s = parseSpan(src);
    if (!s || s.r1 <= s.r0) { push("error", t("pivot.badSource")); return; }
    try {
      setFields(await fieldsOf(s));
      if (keep) setD(keep);
    } catch (e) { fail(e); }
  };
  // a pivot made earlier is edited from its saved definition; a selection with data loads its fields at once
  useEffect(() => {
    let live = true;
    if (!single) {
      fieldsOf({ r0: bounds.r0, c0: bounds.c0, r1: bounds.r1, c1: bounds.c1 }).then((f) => live && setFields(f)).catch(() => undefined);
    }
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const nameOf = (i: number) => fields.find((f) => f.index === i)?.name ?? `#${i + 1}`;
  const infoOf = (i: number) => fields.find((f) => f.index === i);
  const used = (i: number) => d.rows.some((x) => x.field === i) || d.cols.some((x) => x.field === i) ||
    d.values.some((x) => x.field === i) || d.filters.some((x) => x.field === i);
  const zoneOf = (i: number): Zone | null =>
    d.rows.some((x) => x.field === i) ? "rows" : d.cols.some((x) => x.field === i) ? "cols" :
    d.values.some((x) => x.field === i) ? "values" : d.filters.some((x) => x.field === i) ? "filters" : null;

  const move = (i: number, to: Zone | "none") => setD((s) => {
    const n: Draft = {
      ...s,
      rows: s.rows.filter((x) => x.field !== i), cols: s.cols.filter((x) => x.field !== i),
      values: s.values.filter((x) => x.field !== i), filters: s.filters.filter((x) => x.field !== i),
    };
    const kind = infoOf(i)?.kind;
    if (to === "rows" && n.rows.length < 4) n.rows.push({ field: i, group: null });
    else if (to === "cols" && n.cols.length < 2) n.cols.push({ field: i, group: null });
    else if (to === "values" && n.values.length < 6) n.values.push({ field: i, fn: kind === "number" ? "sum" : "count" });
    else if (to === "filters" && n.filters.length < 10) n.filters.push({ field: i, keep: null });
    else if (to !== "none") return s; // that area is full
    return n;
  });
  // a field that is already used elsewhere can still be a value as well (sum of what you also group by)
  const addValue = (i: number) => setD((s) => s.values.length >= 6 ? s : { ...s, values: [...s.values, { field: i, fn: "count" }] });

  const run = async () => {
    if (!spanOf || !outAt) { push("error", t(spanOf ? "pivot.badDest" : "pivot.badSource")); return; }
    if (d.values.length === 0) { push("error", t("pivot.noValues")); return; }
    const p: Pivot = {
      id: d.id, name: "", r0: spanOf.r0, c0: spanOf.c0, r1: spanOf.r1, c1: spanOf.c1,
      out_r: outAt.r, out_c: outAt.c,
      out_r1: items.find((x) => x.id === d.id)?.out_r1 ?? null, out_c1: items.find((x) => x.id === d.id)?.out_c1 ?? null,
      rows: d.rows, cols: d.cols, values: d.values,
      filters: d.filters.flatMap((f) => (f.keep ? [{ field: f.field, keep: f.keep }] : [])),
      total_rows: d.totalRows, total_cols: d.totalCols, auto: d.auto,
    };
    setBusy(true);
    try { await build(p); push("info", t("pivot.built")); } catch (e) { fail(e); } finally { setBusy(false); }
  };

  const chip = (i: number, extra?: React.ReactNode) => (
    <li key={i} className="gv-pv-chip" draggable onDragStart={(e) => { e.dataTransfer.setData("text/plain", String(i)); setDrag(i); }} onDragEnd={() => setDrag(null)}>
      <span className="gv-pv-name">{nameOf(i)}</span>
      {extra}
      <select aria-label={t("pivot.moveTo", { name: nameOf(i) })} value={zoneOf(i) ?? "none"} onChange={(e) => move(i, e.target.value as Zone | "none")}>
        <option value="none">{t("pivot.zone.none")}</option>
        {ZONES.map((z) => <option key={z} value={z}>{t(`pivot.zone.${z}` as MessageKey)}</option>)}
      </select>
    </li>
  );

  const groupSel = (list: "rows" | "cols", idx: number) => {
    const x = d[list][idx]!;
    if (infoOf(x.field)?.kind !== "date") return null;
    return (
      <select aria-label={t("pivot.group")} value={x.group ?? ""} onChange={(e) => setD((s) => ({
        ...s, [list]: s[list].map((y, k) => (k === idx ? { ...y, group: (e.target.value || null) as Group } : y)) }))}>
        <option value="">{t("pivot.group.none")}</option>
        {GROUPS.map((g) => <option key={g} value={g}>{t(`pivot.group.${g}` as MessageKey)}</option>)}
      </select>
    );
  };

  return (
    <section className="panel gv-pv" aria-labelledby="pv-title">
      <header className="panel-head">
        <h2 id="pv-title">{t("pivot.title")}</h2>
        <Button onClick={onClose} aria-label={t("shell.panelClose")}>{t("shell.panelClose")}</Button>
      </header>
      <p className="muted">{t("pivot.help")}</p>
      {items.length > 0 ? (
        <div className="field">{t("pivot.mine")}
          <ul className="gv-pv-mine">
            {items.map((p) => (
              <li key={p.id}>
                <span dir="ltr">{span(p)} → {addr(p.out_r, p.out_c)}</span>
                <Button onClick={() => void load(span(p), fromPivot(p))}>{t("pivot.edit")}</Button>
                <Button onClick={() => { if (window.confirm(t("pivot.removeConfirm"))) void remove(p.id).catch(fail); }}>{t("pivot.remove")}</Button>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      <label className="field">{t("pivot.source")}
        <input data-testid="pv-src" dir="ltr" value={d.src} aria-invalid={!spanOf && d.src !== ""} onChange={(e) => setD({ ...d, src: e.target.value })} />
      </label>
      <p className="muted">{t("pivot.sourceHint")}</p>
      <Button onClick={() => void load(d.src)}>{t("pivot.loadFields")}</Button>

      {fields.length > 0 ? (
        <>
          <h3>{t("pivot.fields")}</h3>
          <ul className="gv-pv-fields" data-testid="pv-fields">{fields.map((f) => chip(f.index))}</ul>
          <div className="gv-pv-zones">
            {ZONES.map((z) => (
              <div key={z} className="gv-pv-zone" data-zone={z} onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault();
                  const raw = e.dataTransfer.getData("text/plain");
                  const f = raw !== "" ? Number(raw) : drag;
                  if (f !== null && Number.isInteger(f)) { if (z === "values" && used(f) && zoneOf(f) !== "values") addValue(f); else move(f, z); }
                  setDrag(null);
                }}>
                <strong>{t(`pivot.zone.${z}` as MessageKey)}</strong>
                <ul>
                  {z === "rows" && d.rows.map((x, k) => chip(x.field, groupSel("rows", k)))}
                  {z === "cols" && d.cols.map((x, k) => chip(x.field, groupSel("cols", k)))}
                  {z === "values" && d.values.map((x, k) => (
                    <li key={`${x.field}-${k}`} className="gv-pv-chip">
                      <span className="gv-pv-name">{nameOf(x.field)}</span>
                      <select aria-label={t("pivot.calc")} value={x.fn} onChange={(e) => setD((s) => ({ ...s, values: s.values.map((y, j) => (j === k ? { ...y, fn: e.target.value as Fn } : y)) }))}>
                        {FNS.map((fn) => <option key={fn} value={fn}>{t(`pivot.fn.${fn}` as MessageKey)}</option>)}
                      </select>
                      <Button aria-label={t("pivot.removeField", { name: nameOf(x.field) })} onClick={() => setD((s) => ({ ...s, values: s.values.filter((_, j) => j !== k) }))}><Icon name="close" /></Button>
                    </li>
                  ))}
                  {z === "filters" && d.filters.map((x) => {
                    const info = infoOf(x.field);
                    const all = info?.labels ?? [];
                    return (
                      <li key={x.field} className="gv-pv-chip gv-pv-filter">
                        <details>
                          <summary>{nameOf(x.field)}{x.keep ? ` (${x.keep.length}/${all.length})` : ""}</summary>
                          {info?.more ? <p className="muted">{t("pivot.filterMore")}</p> : (
                            <div className="gv-pv-labels">
                              {all.map((lb) => (
                                <label key={lb}><input type="checkbox" checked={x.keep ? x.keep.includes(lb) : true}
                                  onChange={(e) => setD((s) => ({ ...s, filters: s.filters.map((y) => {
                                    if (y.field !== x.field) return y;
                                    const cur = y.keep ?? all;
                                    const next = e.target.checked ? [...cur, lb] : cur.filter((v) => v !== lb);
                                    return { ...y, keep: next.length === all.length ? null : next };
                                  }) }))} /> {lb}</label>
                              ))}
                            </div>
                          )}
                        </details>
                        <Button aria-label={t("pivot.removeField", { name: nameOf(x.field) })} onClick={() => move(x.field, "none")}>✕</Button>
                      </li>
                    );
                  })}
                </ul>
                {(z === "rows" ? d.rows : z === "cols" ? d.cols : z === "values" ? d.values : d.filters).length === 0 ? <p className="muted">{t("pivot.dropHere")}</p> : null}
              </div>
            ))}
          </div>
          <label className="field">{t("pivot.dest")}
            <input data-testid="pv-out" dir="ltr" value={d.out} aria-invalid={!outAt && d.out !== ""} onChange={(e) => setD({ ...d, out: e.target.value })} />
          </label>
          <label><input type="checkbox" checked={d.totalRows} onChange={(e) => setD({ ...d, totalRows: e.target.checked })} /> {t("pivot.totalRows")}</label>
          <label><input type="checkbox" checked={d.totalCols} onChange={(e) => setD({ ...d, totalCols: e.target.checked })} /> {t("pivot.totalCols")}</label>
          <label><input type="checkbox" checked={d.auto} onChange={(e) => setD({ ...d, auto: e.target.checked })} /> {t("pivot.auto")}</label>
          <div className="op-row">
            <Button data-testid="pv-build" disabled={busy} onClick={() => void run()}>{t(items.some((x) => x.id === d.id) ? "pivot.update" : "pivot.build")}</Button>
          </div>
        </>
      ) : null}
    </section>
  );
}

