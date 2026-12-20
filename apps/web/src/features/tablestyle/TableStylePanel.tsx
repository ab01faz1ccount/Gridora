// "Format as table" (Excel: Format as Table): a header row, banded rows and an optional total row for the selected range.
// The look is one undo step; the total row's formulas (SUBTOTAL, so a filter is respected) are another.
import type { Cell } from "@contracts";
import { useState } from "react";
import { errorKey } from "@/api/errors";
import { Button } from "@/components/Button";
import { editFor } from "@/grid/parseInput";
import type { WorkbookEditor } from "@/grid/editing";
import { columnLetters } from "@/grid/geometry";
import type { RangeBounds } from "@/grid/selection";
import { useT } from "@/i18n";
import { useUi } from "@/state/ui";
import { PALETTES, planStyle, totalFormula, type TotalFn } from "./tableStyle";

interface Props {
  editor: WorkbookEditor;
  sheetId: string;
  bounds: RangeBounds;
  cellAt: (r: number, c: number) => Cell | undefined;
  onClose: () => void;
}

const FNS: TotalFn[] = ["none", "sum", "average", "count", "min", "max"];
const textOf = (c: Cell | undefined): string => {
  const v = c?.v;
  return !v ? "" : v.k === "str" ? v.s : v.k === "num" ? String(v.n) : "";
};

export function TableStylePanel({ editor, sheetId, bounds, cellAt, onClose }: Props) {
  const t = useT();
  const push = useUi((s) => s.pushToast);
  const [pal, setPal] = useState(PALETTES[0]!.id);
  const [banded, setBanded] = useState(true);
  const [total, setTotal] = useState(false);
  const [fns, setFns] = useState<Record<number, TotalFn>>({});
  const [busy, setBusy] = useState(false);
  const rows = bounds.r1 - bounds.r0 + 1, cols = bounds.c1 - bounds.c0 + 1;
  const okShape = rows >= 2 && cols >= 1;
  const palette = PALETTES.find((p) => p.id === pal) ?? PALETTES[0]!;
  const colList = Array.from({ length: cols }, (_, i) => bounds.c0 + i);
  const plan = planStyle(sheetId, bounds, palette, banded, total);
  const below = bounds.r1 + 1;
  const occupied = total && colList.some((c) => cellAt(below, c)?.v);

  const apply = async () => {
    setBusy(true);
    try {
      if (total) {
        const edits = colList.flatMap((c, i) => {
          const fn = fns[c] ?? "none";
          if (fn !== "none") return [editFor(below, c, totalFormula(fn, columnLetters(c), bounds.r0 + 2, bounds.r1 + 1))];
          return i === 0 ? [editFor(below, c, t("tstyle.totalLabel"), { asText: true })] : [];
        });
        await editor.edit(sheetId, edits);
      }
      await editor.write(`/workbooks/${editor.workbookId}/sheets/${sheetId}/format`, (base_seq) => ({
        base_seq, range: plan.range, change: plan.change, extra: plan.extra,
      }));
      push("info", t("tstyle.done"));
      onClose();
    } catch (e) {
      push("error", t(errorKey(e)));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="panel" aria-labelledby="tstyle-title">
      <header className="panel-head">
        <h2 id="tstyle-title">{t("tstyle.title")}</h2>
        <Button onClick={onClose} aria-label={t("shell.panelClose")}>{t("shell.panelClose")}</Button>
      </header>
      <p className="muted">{t("tstyle.help")}</p>
      {!okShape ? <p role="alert">{t("tstyle.small")}</p> : null}
      <div className="field">
        <span>{t("tstyle.color")}</span>
        <div className="op-row">
          {PALETTES.map((p) => (
            <button key={p.id} type="button" className="gv-textbox-swatch" aria-label={t(`tstyle.c.${p.id}` as never)} aria-pressed={pal === p.id}
              style={{ background: p.header, minInlineSize: 28, blockSize: 28 }} onClick={() => setPal(p.id)} />
          ))}
        </div>
      </div>
      <label className="field"><input type="checkbox" checked={banded} onChange={(e) => setBanded(e.target.checked)} /> {t("tstyle.banded")}</label>
      {banded && plan.bandsCut ? <p className="muted">{t("tstyle.bandsCut")}</p> : null}
      <label className="field"><input type="checkbox" checked={total} onChange={(e) => setTotal(e.target.checked)} /> {t("tstyle.total")}</label>
      {total ? (
        <div className="field">
          <span className="muted">{t("tstyle.totalHelp")}</span>
          {colList.map((c, i) => (
            <label key={c} className="field">{textOf(cellAt(bounds.r0, c)) || columnLetters(c)}
              {i === 0 ? <span className="muted">{" "}{t("tstyle.firstCol")}</span> : null}
              <select value={fns[c] ?? "none"} onChange={(e) => setFns({ ...fns, [c]: e.target.value as TotalFn })}>
                {FNS.map((f) => <option key={f} value={f}>{t(`tstyle.fn.${f}` as never)}</option>)}
              </select>
            </label>
          ))}
          {occupied ? <p role="alert">{t("tstyle.occupied")}</p> : null}
        </div>
      ) : null}
      <div className="op-row">
        <Button variant="primary" disabled={!okShape || busy || occupied} onClick={() => void apply()}>{t("tstyle.apply")}</Button>
      </div>
    </section>
  );
}
