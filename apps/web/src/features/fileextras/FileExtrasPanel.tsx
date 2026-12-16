import type { CompatibilityReport, DefinedName, FileExtras, SheetMeta } from "@contracts";
import { Button } from "@/components/Button";
import { cellAddress } from "@/features/explain/ExplainPanel";
import { useT, type MessageKey } from "@/i18n";
import { formatNumber } from "@/i18n/format";
import { usePrefs } from "@/state/prefs";
import { nameTarget } from "./names";

const count = (r: CompatibilityReport | undefined, code: string): number => {
  const m = /^(\d+)\b/.exec(r?.items.find((i) => i.code === code)?.message ?? "");
  return r?.items.some((i) => i.code === code) ? Number(m?.[1] ?? 1) : 0;
};

/** What the opened Excel file carries besides cells: comments, names, links, macros, shapes and pictures; each with what Gridora does with it. */
export function FileExtrasPanel({ extras, names, sheets, report, onGo, onClose }: {
  extras: FileExtras; names: DefinedName[]; sheets: SheetMeta[]; report: CompatibilityReport | undefined;
  onGo: (sheetId: string, r: number, c: number) => void; onClose: () => void;
}) {
  const t = useT();
  const digits = usePrefs((s) => s.digits);
  const n = (v: number) => formatNumber(v, digits, 0);
  const sheetName = (id: string) => sheets.find((s) => s.id === id)?.name ?? "";
  const macros = count(report, "xlsx.vba_project") > 0;
  const shapes = count(report, "xlsx.drawing"), images = count(report, "xlsx.image");
  const section = (id: string, title: MessageKey, body: React.ReactNode) => (
    <section aria-labelledby={`fx-${id}`} className="fx-sec"><h3 id={`fx-${id}`}>{t(title)}</h3>{body}</section>
  );
  return (
    <section className="panel" aria-labelledby="fx-title">
      <header className="panel-head">
        <h2 id="fx-title">{t("fx.title")}</h2>
        <Button onClick={onClose}>{t("shell.panelClose")}</Button>
      </header>
      <p className="muted">{t("fx.intro")}</p>

      {section("comments", "fx.comments", (
        <>
          <p className="muted">{t("fx.commentsWhat")}</p>
          {extras.comments.length === 0 ? <p>{t("fx.none")}</p> : (
            <ul className="fx-list">
              {extras.comments.map((c, i) => (
                <li key={`${c.sheet_id}-${c.r}-${c.c}-${i}`}>
                  <div><strong dir="ltr">{sheetName(c.sheet_id)}!{cellAddress(c.r, c.c)}</strong>
                    {c.author ? <span className="muted"> · {c.author}</span> : null}
                    {c.threaded ? <span className="muted"> · {t("fx.threaded")}</span> : null}</div>
                  <div className="fx-text" dir="auto">{c.text}</div>
                  <Button onClick={() => onGo(c.sheet_id, c.r, c.c)}>{t("fx.go")}</Button>
                </li>
              ))}
            </ul>
          )}
        </>
      ))}

      {section("names", "fx.names", (
        <>
          <p className="muted">{t("fx.namesWhat")}</p>
          {names.length === 0 ? <p>{t("fx.none")}</p> : (
            <ul className="fx-list">
              {names.map((d) => {
                const to = nameTarget(d, sheets);
                return (
                  <li key={`${d.scope}-${d.name}`}>
                    <div><strong dir="ltr">{d.name}</strong> <span className="muted" dir="ltr">{d.ref}</span>
                      {d.scope !== "workbook" ? <span className="muted"> · {t("fx.scopeSheet", { sheet: sheetName(d.scope) })}</span> : null}</div>
                    {to ? <Button onClick={() => onGo(to.sheetId, to.r, to.c)}>{t("fx.go")}</Button> : <span className="muted">{t("fx.noJump")}</span>}
                  </li>
                );
              })}
            </ul>
          )}
        </>
      ))}

      {section("links", "fx.links", (
        <>
          <p className="muted">{t("fx.linksWhat")}</p>
          {extras.external_links.length === 0 ? <p>{t("fx.none")}</p> : (
            <ul className="fx-list">{extras.external_links.map((l) => <li key={l}><bdi dir="ltr">{l}</bdi></li>)}</ul>
          )}
        </>
      ))}

      {section("macros", "fx.macros", (
        <p>{macros ? t("fx.macrosYes") : t("fx.macrosNo")}</p>
      ))}

      {section("shapes", "fx.shapes", (
        <>
          <p className="muted">{t("fx.shapesWhat")}</p>
          <p>{shapes + images === 0 ? t("fx.none") : t("fx.shapesCount", { shapes: n(shapes), images: n(images) })}</p>
        </>
      ))}
    </section>
  );
}
