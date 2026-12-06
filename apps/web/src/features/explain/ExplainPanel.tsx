/** "Explain this cell": the formula in plain words, what it reads and, for an error, the likely reasons with a way to go to
 *  the cell concerned. Read only (rule based, from the server); nothing here changes the sheet. */
import type { Cell, CellExplanation, CellValue, ExplainCause, ExplainRef } from "@contracts";
import { useQuery } from "@tanstack/react-query";
import { errorKey } from "@/api/errors";
import { cellHistory, explainCell } from "@/api/panels";
import { Button } from "@/components/Button";
import { columnLetters } from "@/grid/geometry";
import { localizeDigits } from "@/grid/cellText";
import { MESSAGE_KEYS, useT, type MessageKey } from "@/i18n";
import { usePrefs } from "@/state/prefs";

interface Props {
  workbookId: string; sheetId: string; r: number; c: number; version: number;
  onGo: (r: number, c: number) => void; onClose: () => void;
}

const ERROR_KEYS: Record<string, string> = {
  "#DIV/0!": "div0", "#N/A": "na", "#NAME?": "name", "#NULL!": "null", "#NUM!": "num", "#REF!": "ref", "#VALUE!": "value",
  "#SPILL!": "spill", "#CALC!": "calc", "#CIRC!": "circ",
};

export const cellAddress = (r: number, c: number) => `${columnLetters(c)}${r + 1}`;

function valueText(v: CellValue | null | undefined): string {
  if (!v) return "";
  switch (v.k) {
    case "num": return String(v.n);
    case "str": return v.s;
    case "bool": return v.b ? "TRUE" : "FALSE";
    case "err": return v.e;
    default: return "";
  }
}

export function ExplainPanel({ workbookId, sheetId, r, c, version, onGo, onClose }: Props) {
  const t = useT();
  const digits = usePrefs((s) => s.digits);
  const q = useQuery({
    queryKey: ["explain", workbookId, sheetId, r, c, version], staleTime: 0, gcTime: 0, retry: false,
    queryFn: () => explainCell(workbookId, sheetId, r, c),
  });
  const log = useQuery({
    queryKey: ["cellhistory", workbookId, sheetId, r, c, version], staleTime: 0, gcTime: 0, retry: false,
    queryFn: () => cellHistory(workbookId, sheetId, r, c),
  });
  const locale = usePrefs((s) => s.locale);
  const when = (iso: string) => {
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? iso
      : new Intl.DateTimeFormat(locale === "fa" ? "fa-IR" : "en", { dateStyle: "short", timeStyle: "short" }).format(d);
  };
  const shown = (cell: Cell | null | undefined) => (cell?.f ? cell.f : valueText(cell?.v) || t("cellHistory.empty_value"));
  const num = (v: unknown) => localizeDigits(String(v ?? ""), digits);
  const ex: CellExplanation | undefined = q.data;
  const addr = cellAddress(r, c);

  const causeText = (k: ExplainCause) => {
    const cell = k.r != null && k.c != null ? cellAddress(k.r, k.c) : "";
    return t(`explain.cause.${k.kind}` as MessageKey, {
      cell, function: String(k.detail["function"] ?? ""), name: String(k.detail["name"] ?? ""),
      error: String(k.detail["error"] ?? ""), why: t(`explain.why.${String(k.detail["why"] ?? "text")}` as MessageKey),
    });
  };
  const refText = (ref: ExplainRef) => {
    const a = ref.cells === 1 ? cellAddress(ref.r0, ref.c0) : `${cellAddress(ref.r0, ref.c0)}:${cellAddress(ref.r1, ref.c1)}`;
    if (ref.cells === 1) return `${a} = ${valueText(ref.value) || t("explain.empty")}`;
    return `${a} (${t("explain.rangeFacts", { numbers: num(ref.numbers), texts: num(ref.texts), blanks: num(ref.blanks), errors: num(ref.errors) })})`;
  };

  return (
    <section className="panel" aria-labelledby="explain-title">
      <header className="panel-head">
        <h2 id="explain-title">{t("explain.title", { cell: addr })}</h2>
        <Button onClick={onClose} aria-label={t("shell.panelClose")}>{t("shell.panelClose")}</Button>
      </header>
      {q.isPending ? <p className="muted" role="status">{t("explain.loading")}</p> : null}
      {q.isError ? <p role="alert">{t(errorKey(q.error))}</p> : null}
      {ex ? (
        <>
          {!ex.formula && !ex.error ? <p>{t("explain.plain", { value: valueText(ex.value) || t("explain.empty") })}</p> : null}
          {ex.formula ? <p><bdi dir="ltr" className="mono">{ex.formula}</bdi></p> : null}
          {ex.error ? (
            <div role="alert">
              <strong>{ex.error}</strong>{" "}
              {ERROR_KEYS[ex.error] ? t(`explain.error.${ERROR_KEYS[ex.error]}` as MessageKey) : t("explain.error.other")}
            </div>
          ) : null}
          {ex.causes.length > 0 ? (
            <>
              <h3>{t("explain.causes")}</h3>
              <ul className="op-list">
                {ex.causes.map((k, i) => (
                  <li key={`${k.kind}:${i}`}>
                    <div className="op-item">
                      <span>{causeText(k)}</span>
                      <span className="muted">{t(`explain.fix.${k.kind}` as MessageKey)}</span>
                      {k.r != null && k.c != null && !k.sheet_id ? <Button onClick={() => onGo(k.r!, k.c!)}>{t("explain.go", { cell: cellAddress(k.r, k.c) })}</Button> : null}
                    </div>
                  </li>
                ))}
              </ul>
            </>
          ) : ex.error ? <p className="muted">{t("explain.noCause")}</p> : null}
          {ex.functions.length > 0 ? (
            <>
              <h3>{t("explain.uses")}</h3>
              <ul>
                {ex.functions.map((f) => (
                  <li key={f}><bdi dir="ltr" className="mono">{f}</bdi>: {MESSAGE_KEYS.includes(`explain.fn.${f}` as MessageKey) ? t(`explain.fn.${f}` as MessageKey) : t("explain.fn.unknown")}</li>
                ))}
              </ul>
            </>
          ) : null}
          {ex.references.length > 0 ? (
            <>
              <h3>{t("explain.reads")}</h3>
              <ul>{ex.references.map((ref, i) => <li key={i}><bdi dir="ltr">{refText(ref)}</bdi></li>)}</ul>
            </>
          ) : null}
        </>
      ) : null}
      {log.data ? (
        <>
          <h3>{t("cellHistory.title")}</h3>
          {log.data.changes.length === 0 ? <p className="muted">{t("cellHistory.empty")}</p> : (
            <ol className="history-list">
              {log.data.changes.map((ch) => (
                <li key={ch.seq} className={ch.undone ? "history-undone" : undefined}>
                  <div dir="auto">{t("cellHistory.change", { before: `\u2068${shown(ch.before)}\u2069`, after: `\u2068${shown(ch.after)}\u2069` })}</div>
                  <div className="muted history-meta">
                    <time dateTime={ch.created_at}>{when(ch.created_at)}</time>
                    {ch.undone ? <> · {t("cellHistory.undone")}</> : null}
                  </div>
                </li>
              ))}
            </ol>
          )}
          {log.data.truncated ? <p className="muted">{t("cellHistory.truncated")}</p> : null}
        </>
      ) : null}
    </section>
  );
}
