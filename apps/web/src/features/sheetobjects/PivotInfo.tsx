import type { ExcelPivot } from "@contracts";
import { Button } from "@/components/Button";
import { columnLetters } from "@/grid/geometry";
import { useT, type MessageKey } from "@/i18n";
import { rebuild } from "./pivot";

const list = (xs: string[]) => xs.join(" ، ");

/** What a pivot table of the opened file is: where, from which cells, how laid out; and the button that makes our own copy. */
export function PivotInfo({ pivot, sheetName, onBuild, onClose }: {
  pivot: ExcelPivot; sheetName: string; onBuild: (p: ExcelPivot) => void; onClose: () => void;
}) {
  const t = useT();
  const l = pivot.location;
  const at = `${columnLetters(l.c0)}${l.r0 + 1}:${columnLetters(l.c1)}${l.r1 + 1}`;
  const plan = rebuild(pivot, sheetName);
  const source = pivot.source_ref ? `${pivot.source_sheet ?? ""}!${pivot.source_ref}` : pivot.source_name ?? "";
  const row = (k: MessageKey, v: string) => v ? <><dt>{t(k)}</dt><dd><bdi>{v}</bdi></dd></> : null;
  return (
    <section className="panel" aria-labelledby="pivot-title">
      <header className="panel-head">
        <h2 id="pivot-title">{t("sheetobj.pivotTitle", { name: pivot.name })}</h2>
        <Button onClick={onClose} aria-label={t("shell.panelClose")}>{t("shell.panelClose")}</Button>
      </header>
      <p className="muted">{t("sheetobj.pivotWhat")}</p>
      <dl className="kv">
        {row("sheetobj.pivotAt", at)}
        {row("sheetobj.pivotSource", source)}
        {row("sheetobj.pivotRows", list(pivot.rows))}
        {row("sheetobj.pivotCols", list(pivot.cols))}
        {row("sheetobj.pivotValues", list(pivot.values.map((v) => `${v.name ?? v.field} (${t(`sheetobj.fn.${v.func}` as MessageKey)})`)))}
        {row("sheetobj.pivotFilters", list(pivot.filters))}
      </dl>
      {pivot.warnings.map((w) => <p key={w} className="muted" role="note">{t(`sheetobj.pivotWarn.${w}` as MessageKey)}</p>)}
      {plan.ok ? plan.notes.map((n) => <p key={n} className="muted" role="note">{t(`sheetobj.rebuildNote.${n}` as MessageKey)}</p>) : <p role="note">{t(`sheetobj.rebuildWhy.${plan.why}` as MessageKey)}</p>}
      <div className="panel-actions">
        <Button variant="primary" disabled={!plan.ok} onClick={() => onBuild(pivot)}>{t("sheetobj.rebuild")}</Button>
      </div>
    </section>
  );
}
