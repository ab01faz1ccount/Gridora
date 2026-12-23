// Print a sheet: choose what to print and how it sits on the paper (the settings of Excel's Page Layout),
// and the sheet is fitted to the page so that it is not cut off or crooked.
import type { Cell, CellWindow, SheetMeta, StyleInfo } from "@contracts";
import { useState } from "react";
import { api } from "@/api/client";
import { errorKey } from "@/api/errors";
import { Button } from "@/components/Button";
import type { RangeBounds } from "@/grid/selection";
import { useT } from "@/i18n";
import { usePrefs } from "@/state/prefs";
import { useUi } from "@/state/ui";
import { DEFAULT_SETUP, PAPER_MM, type Fit, type Orientation, type Paper, type PageSetup } from "./pageSetup";
import { printDocument } from "./printFrame";
import type { Shape } from "@/features/shapes/shapeApi";
import type { TextBox } from "@/features/textbox/textBoxApi";
import { buildSheetHtml, type PrintData } from "./sheetHtml";

const MAX_ROWS = 5000, MAX_COLS = 60, CHUNK = 500;

interface Props {
  workbookId: string;
  sheet: SheetMeta;
  bounds: RangeBounds;
  hiddenRows: ReadonlyArray<readonly [number, number]>;
  rowHeights: Readonly<Record<number, number>>;
  merges: readonly { r0: number; c0: number; r1: number; c1: number }[];
  shapes?: readonly Shape[];
  boxes?: readonly TextBox[];
  onClose: () => void;
}

type What = "selection" | "all";

export function PrintPanel({ workbookId, sheet, bounds, hiddenRows, rowHeights, merges, shapes, boxes, onClose }: Props) {
  const t = useT();
  const prefs = usePrefs();
  const push = useUi((s) => s.pushToast);
  const several = bounds.r1 > bounds.r0 || bounds.c1 > bounds.c0;
  const [what, setWhat] = useState<What>(several ? "selection" : "all");
  const [setup, setSetup] = useState<PageSetup>(DEFAULT_SETUP);
  const [busy, setBusy] = useState(false);
  const set = <K extends keyof PageSetup>(k: K, v: PageSetup[K]) => setSetup((s) => ({ ...s, [k]: v }));

  const run = async () => {
    setBusy(true);
    try {
      const r0 = what === "selection" ? bounds.r0 : 0;
      const c0 = what === "selection" ? bounds.c0 : 0;
      const r1 = Math.min(what === "selection" ? bounds.r1 : sheet.row_count - 1, r0 + MAX_ROWS - 1);
      const c1 = Math.min(what === "selection" ? bounds.c1 : sheet.col_count - 1, c0 + MAX_COLS - 1);
      const rows = Math.max(1, r1 - r0 + 1), cols = Math.max(1, c1 - c0 + 1);
      const cells = new Map<string, Cell>();
      for (let r = r0; r <= r1; r += CHUNK) {
        const win = await api.get<CellWindow>(`/workbooks/${workbookId}/sheets/${sheet.id}/cells`, {
          query: { r0: r, c0, rows: Math.min(CHUNK, r1 - r + 1), cols },
        });
        for (const cell of win.cells) cells.set(`${cell.r}:${cell.c}`, cell);
      }
      const ids = [...new Set([...cells.values()].map((c) => c.s).filter((s): s is number => !!s))];
      const styles = new Map<number, StyleInfo>();
      for (let i = 0; i < ids.length; i += 400) {
        const got = await api.get<StyleInfo[]>(`/workbooks/${workbookId}/styles`, { query: { ids: ids.slice(i, i + 400).join(",") } });
        for (const s of got) styles.set(s.id, s);
      }
      const hidden = new Set<number>();
      for (const [a, b] of hiddenRows) for (let r = Math.max(a, r0); r <= Math.min(b, r1); r++) hidden.add(r);
      const data: PrintData = { r0, c0, rows, cols, cells, styles, rtl: sheet.rtl, title: sheet.name, hiddenRows: hidden, rowHeights, merges, shapes, boxes,
        pageWord: t("print.pageWord"), ofWord: t("print.ofWord") };
      const { html } = buildSheetHtml(data, setup, {
        digits: prefs.digits, calendar: prefs.calendar, locale: prefs.locale, trueText: t("grid.true"), falseText: t("grid.false"),
      });
      await printDocument(html);
    } catch (e) {
      push("error", t(errorKey(e)));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="panel" aria-labelledby="print-title">
      <header className="panel-head">
        <h2 id="print-title">{t("print.title")}</h2>
        <Button onClick={onClose} aria-label={t("shell.panelClose")}>{t("shell.panelClose")}</Button>
      </header>
      <p className="muted">{t("print.help")}</p>
      <fieldset className="field">
        <legend>{t("print.what")}</legend>
        <label><input type="radio" name="print-what" checked={what === "selection"} disabled={!several} onChange={() => setWhat("selection")} /> {t("print.selection")}</label>
        <label><input type="radio" name="print-what" checked={what === "all"} onChange={() => setWhat("all")} /> {t("print.all")}</label>
      </fieldset>
      <label className="field">{t("print.paper")}
        <select value={setup.paper} onChange={(e) => set("paper", e.target.value as Paper)}>
          {(Object.keys(PAPER_MM) as Paper[]).map((p) => <option key={p} value={p}>{p}</option>)}
        </select>
      </label>
      <label className="field">{t("print.orientation")}
        <select value={setup.orientation} onChange={(e) => set("orientation", e.target.value as Orientation)}>
          <option value="auto">{t("print.orientation.auto")}</option>
          <option value="portrait">{t("print.orientation.portrait")}</option>
          <option value="landscape">{t("print.orientation.landscape")}</option>
        </select>
      </label>
      <label className="field">{t("print.fit")}
        <select value={setup.fit} onChange={(e) => set("fit", e.target.value as Fit)}>
          <option value="width">{t("print.fit.width")}</option>
          <option value="page">{t("print.fit.page")}</option>
          <option value="none">{t("print.fit.none")}</option>
        </select>
      </label>
      {setup.fit === "none" ? (
        <label className="field">{t("print.scale")}
          <input type="number" min={10} max={400} value={setup.scalePct} onChange={(e) => set("scalePct", Number(e.target.value) || 100)} />
        </label>
      ) : null}
      <label className="field">{t("print.margin")}
        <input type="number" min={0} max={40} value={setup.marginMm} onChange={(e) => set("marginMm", Math.min(40, Math.max(0, Number(e.target.value) || 0)))} />
      </label>
      <label className="field"><input type="checkbox" checked={setup.gridlines} onChange={(e) => set("gridlines", e.target.checked)} /> {t("print.gridlines")}</label>
      <label className="field"><input type="checkbox" checked={setup.headings} onChange={(e) => set("headings", e.target.checked)} /> {t("print.headings")}</label>
      <label className="field"><input type="checkbox" checked={setup.repeatHeader} onChange={(e) => set("repeatHeader", e.target.checked)} /> {t("print.repeatHeader")}</label>
      <label className="field">{t("print.headerText")}
        <input type="text" value={setup.headerText} maxLength={120} onChange={(e) => set("headerText", e.target.value)} />
      </label>
      <label className="field">{t("print.footerText")}
        <input type="text" value={setup.footerText} maxLength={120} onChange={(e) => set("footerText", e.target.value)} />
      </label>
      <label className="field"><input type="checkbox" checked={setup.pageNumbers} onChange={(e) => set("pageNumbers", e.target.checked)} /> {t("print.pageNumbers")}</label>
      <p className="muted">{t("print.headerNote")}</p>
      <div className="op-row">
        <Button variant="primary" onClick={() => void run()} disabled={busy}>{busy ? t("print.preparing") : t("print.go")}</Button>
      </div>
    </section>
  );
}
