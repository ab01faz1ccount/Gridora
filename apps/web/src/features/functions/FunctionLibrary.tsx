/** The function library: pick a function by what it does, fill in plain fields, and it is written into the cell. */
import { useMemo, useState } from "react";
import { Button } from "@/components/Button";
import { useT, type MessageKey } from "@/i18n";
import { formatNumber } from "@/i18n/format";
import { usePrefs } from "@/state/prefs";
import { buildFormula, type FieldError } from "./build";
import { CATEGORIES, FUNCTIONS, SAMPLE, SAMPLE_DB, functionById, searchFunctions, type FnArg, type FnSpec } from "./catalog";

export interface LibraryTarget {
  /** the cell the formula goes into, as the person reads it (B7) */
  ref: string;
  hasContent: boolean;
}

const GROUPS = ["math", "stats", "text", "date", "logic", "lookup", "fin", "arr", "eng", "db"] as const;

export function FunctionLibrary({ initialId, selectionRef, selectionIsRange, target, wholeTable, onInsert, onClose }: {
  initialId?: string;
  /** the selected cells as an address (A1:A5), or "" */
  selectionRef: string;
  selectionIsRange: boolean;
  target: LibraryTarget;
  /** the same rows across every column of the table around a range, or null when the range already covers it */
  wholeTable?: (ref: string) => string | null;
  onInsert: (formula: string) => Promise<void>;
  onClose: () => void;
}) {
  const t = useT();
  const locale = usePrefs((s) => s.locale);
  const digits = usePrefs((s) => s.digits);
  const fa = locale === "fa";
  const [query, setQuery] = useState("");
  const [group, setGroup] = useState<(typeof GROUPS)[number]>(() => {
    const g = initialId ? functionById(initialId)?.cat.split(".")[0] : undefined;
    return GROUPS.find((x) => x === g) ?? "math";
  });
  const [picked, setPicked] = useState<FnSpec | undefined>(initialId ? functionById(initialId) : undefined);
  const [values, setValues] = useState<string[]>(() => prefill(initialId ? functionById(initialId) : undefined, selectionRef, selectionIsRange));
  const [shown, setShown] = useState(false); // errors appear after the first try to insert
  const [busy, setBusy] = useState(false);

  const list: FnSpec[] = useMemo(
    () => (query.trim() ? searchFunctions(query) : FUNCTIONS.filter((f) => !f.legacy && f.cat.startsWith(`${group}.`))),
    [query, group],
  );
  const built = picked ? buildFormula(picked, values) : null;

  const choose = (f: FnSpec) => {
    setPicked(f);
    setValues(prefill(f, selectionRef, selectionIsRange));
    setShown(false);
  };
  const run = () => {
    if (!built) return;
    setShown(true);
    if (!built.formula || busy) return;
    setBusy(true);
    onInsert(built.formula).then(onClose, () => undefined).finally(() => setBusy(false));
  };
  const set = (i: number, v: string) => setValues((old) => Object.assign([...old], { [i]: v }));

  const fieldError = (e: FieldError | undefined, a: FnArg): string | null =>
    !shown || !e ? null : e === "required" ? t("fnlib.required")
      : e === "gap" ? t("fnlib.gap")
        : a.kind === "choice" ? t("fnlib.badChoice") : a.kind === "number" ? t("fnlib.badNumber") : a.kind === "condition" ? t("fnlib.badCondition") : t("fnlib.badRange");

  return (
    <section className="panel fnlib" aria-labelledby="fnlib-title">
      <header className="panel-head">
        <h2 id="fnlib-title">{t("fnlib.title")}</h2>
        <Button onClick={onClose} aria-label={t("shell.panelClose")}>{t("shell.panelClose")}</Button>
      </header>
      <div className="fnlib-body">
        <div className="fnlib-pick">
          <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} data-autofocus={initialId ? undefined : true}
            placeholder={t("fnlib.search")} aria-label={t("fnlib.search")} />
          {query.trim() ? null : (
            <div role="tablist" aria-label={t("fnlib.groups")} className="fnlib-groups">
              {GROUPS.map((g) => (
                <button key={g} type="button" role="tab" aria-selected={group === g} className={"tab" + (group === g ? " tab-active" : "")}
                  onClick={() => setGroup(g)}>{t(`fnlib.group.${g}` as MessageKey)}</button>
              ))}
            </div>
          )}
          <div className="fnlib-list" role="listbox" aria-label={t("fnlib.list")}>
            {list.length === 0 ? <p className="muted">{t("fnlib.none")}</p> : null}
            {list.map((f, i) => {
              const cat = CATEGORIES.find((c) => c.id === f.cat);
              const heading = !query.trim() && (i === 0 || list[i - 1]!.cat !== f.cat) ? (fa ? cat?.fa : cat?.en) : null;
              return (
                <div key={f.id}>
                  {heading ? <h3 className="fnlib-cat">{heading}</h3> : null}
                  <button type="button" role="option" aria-selected={picked?.id === f.id} className={"fnlib-item" + (picked?.id === f.id ? " fnlib-item-on" : "")}
                    onClick={() => choose(f)}>
                    <span className="fnlib-name">{fa ? f.fa : f.en}</span>
                    <span className="fnlib-id" dir="ltr">{f.id}</span>
                  </button>
                </div>
              );
            })}
          </div>
        </div>
        <div className="fnlib-form">
          {!picked || !built ? <p className="muted">{t("fnlib.choose")}</p> : (
            <>
              <h3>{fa ? picked.fa : picked.en} <bdi className="fnlib-id" dir="ltr">{picked.id}</bdi></h3>
              <p>{fa ? picked.sum : picked.sum_en}</p>
              {picked.legacy ? <p className="fnlib-hint" role="note">{t("fnlib.legacy", { name: functionById(picked.legacy)?.[fa ? "fa" : "en"] ?? picked.legacy, id: picked.legacy })}</p> : null}
              {picked.manual ? <p className="fnlib-hint" role="note">{t("fnlib.manual")}</p> : null}
              {(picked.manual ? [] : picked.args).map((a, i) => (
                <div className="field" key={`${picked.id}-${i}`}>
                  <label htmlFor={`fnarg-${i}`}>{fa ? a.fa : a.en}{a.optional ? <span className="muted"> ({t("fnlib.optional")})</span> : null}</label>
                  {a.kind === "choice" ? (
                    <select id={`fnarg-${i}`} value={values[i] ?? ""} onChange={(e) => set(i, e.target.value)} aria-invalid={Boolean(shown && built.errors[i])}>
                      {a.optional ? <option value="">{t("fnlib.default")}</option> : <option value="" disabled>{t("fnlib.pickOne")}</option>}
                      {a.choices?.map((c) => <option key={c.v} value={c.v}>{c.fa}</option>)}
                    </select>
                  ) : (
                    <div className="fnlib-input">
                      <input id={`fnarg-${i}`} type="text" dir="auto" value={values[i] ?? ""} onChange={(e) => set(i, e.target.value)}
                        aria-invalid={Boolean(shown && built.errors[i])} aria-describedby={`fnhint-${i}`}
                        onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); run(); } }} />
                      {(a.kind === "range" || a.kind === "number") && selectionRef ? (
                        <Button size="sm" onClick={() => set(i, selectionRef)}>{t("fnlib.useSelection", { ref: selectionRef })}</Button>
                      ) : null}
                    </div>
                  )}
                  {picked.id === "FILTER" && i === 0 && wholeTable?.(values[0] ?? "") ? (
                    <div className="fnlib-widen">
                      <p className="muted">{t("fnlib.widenNote")}</p>
                      <Button size="sm" onClick={() => set(0, wholeTable(values[0] ?? "") ?? "")}>{t("fnlib.widen", { ref: wholeTable(values[0] ?? "") ?? "" })}</Button>
                    </div>
                  ) : null}
                  <p id={`fnhint-${i}`} className="muted fnlib-hint">{hintFor(a, t)}</p>
                  {fieldError(built.errors[i], a) ? <p role="alert" className="field-error">{fieldError(built.errors[i], a)}</p> : null}
                </div>
              ))}
              <div className="fnlib-example">
                <h4>{t("fnlib.example")}</h4>
                <p><bdi dir="ltr" className="fnlib-code">{picked.example.formula}</bdi>
                  {" → "}
                  {picked.example.volatile ? t("fnlib.random") : <bdi>{picked.example.show ? picked.example.show : typeof picked.example.result === "number" ? formatNumber(picked.example.result, digits, 6) : picked.example.result}</bdi>}</p>
                {picked.spill ? <p className="fnlib-hint" role="note">{t("fnlib.spill")}</p> : null}
              {picked.cat.startsWith("date.") ? <p className="fnlib-hint">{t("fnlib.calendarNote")}</p> : null}
              {picked.example.sample === "db" ? (
                  <>
                    <table className="fnlib-sample" aria-label={t("fnlib.sampleDb")}>
                      <caption className="muted">{t("fnlib.sampleDb")}</caption>
                      <thead><tr>{["J", "K", "L"].map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
                      <tbody>{SAMPLE_DB.table.map((row, r) => <tr key={r}>{row.map((v, c) => <td key={c}>{typeof v === "number" ? formatNumber(v, digits, 6) : v}</td>)}</tr>)}</tbody>
                    </table>
                    <table className="fnlib-sample" aria-label={t("fnlib.sampleCond")}>
                      <caption className="muted">{t("fnlib.sampleCond")}</caption>
                      <thead><tr>{["N"].map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
                      <tbody>{SAMPLE_DB.condition.map((row, r) => <tr key={r}>{row.map((v, c) => <td key={c}>{v}</td>)}</tr>)}</tbody>
                    </table>
                  </>
                ) : picked.example.sample ? (
                  <table className="fnlib-sample" aria-label={t("fnlib.sample")}>
                    <caption className="muted">{t("fnlib.sample")}</caption>
                    <thead><tr>{["A", "B", "C", "D"].map((c) => <th key={c} scope="col">{c}</th>)}</tr></thead>
                    <tbody>{SAMPLE.map((row, r) => <tr key={r}>{row.map((v, c) => <td key={c}>{typeof v === "number" ? formatNumber(v, digits, 6) : v}</td>)}</tr>)}</tbody>
                  </table>
                ) : null}
              </div>
              {picked.manual ? <div className="op-row"><Button onClick={onClose}>{t("fnlib.close")}</Button></div> : <>
              <p className="muted">{t("fnlib.preview")} <bdi dir="ltr" className="fnlib-code">{built.formula ?? "…"}</bdi></p>
              {target.hasContent ? <p className="muted">{t("fnlib.replaces", { ref: target.ref })}</p> : null}
              <div className="op-row">
                <Button variant="primary" onClick={run} disabled={busy}>{t("fnlib.insert", { ref: target.ref })}</Button>
                <Button onClick={onClose}>{t("common.cancel")}</Button>
              </div>
              </>}
            </>
          )}
        </div>
      </div>
    </section>
  );
}

function hintFor(a: FnArg, t: ReturnType<typeof useT>): string {
  if (a.hint) return a.hint;
  switch (a.kind) {
    case "range": return a.more ? t("fnlib.hint.rangeMore") : t("fnlib.hint.range");
    case "number": return t("fnlib.hint.number");
    case "criteria": return t("fnlib.hint.criteria");
    case "condition": return t("fnlib.hint.condition");
    case "value": return t("fnlib.hint.value");
    default: return "";
  }
}

/** The first range field starts out as the selected cells, so "select the numbers, pick Sum" needs no typing. */
function prefill(f: FnSpec | undefined, selectionRef: string, isRange: boolean): string[] {
  const v = (f?.args ?? []).map(() => "");
  const i = (f?.args ?? []).findIndex((a) => a.kind === "range");
  if (f && i >= 0 && isRange && selectionRef) v[i] = selectionRef;
  return v;
}
