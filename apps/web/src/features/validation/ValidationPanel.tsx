/** Make the selected cells a drop-down list (or take the list away). One undoable step. */
import type { SheetMeta } from "@contracts";
import { useState } from "react";
import { Button } from "@/components/Button";
import type { RangeBounds } from "@/grid/selection";
import { cellAddress } from "@/features/explain/ExplainPanel";
import { useT } from "@/i18n";
import { CHECK_MARK, isCheckRule, listRuleAt } from "./rules";
import type { Validation } from "@contracts";

const MAX_ROW = 1_048_575, MAX_COL = 16_383;

interface Props {
  sheet: SheetMeta; bounds: RangeBounds; rules: Validation[];
  onApply: (range: { r0: number; c0: number; r1: number; c1: number }, rule: Validation | null) => Promise<void>;
  onClose: () => void;
}

export function ValidationPanel({ sheet, bounds, rules, onApply, onClose }: Props) {
  const t = useT();
  const here = listRuleAt(rules, bounds.r0, bounds.c0);
  const [mode, setMode] = useState<"list" | "check">(isCheckRule(here) ? "check" : "list");
  const [text, setText] = useState(isCheckRule(here) ? "" : (here?.items ?? []).join("\n"));
  const [on, setOn] = useState(isCheckRule(here) ? here!.items![0]! : t("validation.checkOnDefault"));
  const [off, setOff] = useState(isCheckRule(here) ? here!.items![1]! : t("validation.checkOffDefault"));
  const [allowBlank, setAllowBlank] = useState(here?.allow_blank ?? true);
  const [message, setMessage] = useState(here?.error ?? "");
  const [busy, setBusy] = useState(false);
  // one per line, or separated by a comma (, ،) or semicolon (; ؛): typing "مرد، زن" just works
  const items = text.split(/[\r\n,،;؛]+/).map((x) => x.trim()).filter((x) => x !== "");
  const bad = items.some((x) => x.includes('"')) || items.join(",").length > 255 || items.length > 200;
  // a whole column (or row) stays a whole column: rows added later get the list too
  const wholeCols = bounds.r0 === 0 && bounds.r1 >= sheet.row_count - 1;
  const wholeRows = bounds.c0 === 0 && bounds.c1 >= sheet.col_count - 1;
  const range = {
    r0: bounds.r0, c0: bounds.c0,
    r1: wholeCols && !wholeRows ? MAX_ROW : bounds.r1,
    c1: wholeRows && !wholeCols ? MAX_COL : bounds.c1,
  };
  const replaces = rules.some((v) => !v.editable && v.ranges.some((x) => x.r0 <= range.r1 && x.r1 >= range.r0 && x.c0 <= range.c1 && x.c1 >= range.c0));
  const label = bounds.r0 === bounds.r1 && bounds.c0 === bounds.c1
    ? cellAddress(bounds.r0, bounds.c0) : `${cellAddress(bounds.r0, bounds.c0)}:${cellAddress(bounds.r1, bounds.c1)}`;
  const run = (rule: Validation | null) => {
    setBusy(true);
    onApply(range, rule).then(onClose, () => undefined).finally(() => setBusy(false));
  };
  const checkItems = [on.trim(), off.trim()];
  const checkBad = checkItems.some((x) => x === "" || /[",]/.test(x)) || checkItems[0] === checkItems[1];
  const rule: Validation = mode === "check"
    ? { kind: "list", items: checkItems, ranges: [{ sheet_id: sheet.id, ...range }], allow_blank: true, show_dropdown: false,
        show_error: false, error: null, error_style: "stop", editable: true, prompt_title: CHECK_MARK }
    : {
    kind: "list", items, ranges: [{ sheet_id: sheet.id, ...range }], allow_blank: allowBlank, show_dropdown: true,
    show_error: true, error: message.trim() || null, error_style: "stop", editable: true,
  };
  return (
    <section className="panel" aria-labelledby="validation-title">
      <header className="panel-head">
        <h2 id="validation-title">{t("validation.title")}</h2>
        <Button onClick={onClose} aria-label={t("shell.panelClose")}>{t("shell.panelClose")}</Button>
      </header>
      <div className="op-row" role="tablist">
        <Button role="tab" aria-selected={mode === "list"} onClick={() => setMode("list")}>{t("validation.modeList")}</Button>
        <Button role="tab" aria-selected={mode === "check"} onClick={() => setMode("check")}>{t("validation.modeCheck")}</Button>
      </div>
      {replaces ? <p className="muted" role="note">{t("validation.replacesFileRule")}</p> : null}
      {mode === "check" ? (
        <>
          <p className="muted">{t("validation.checkHint", { range: label })}</p>
          <label className="field">{t("validation.checkOn")}
            <input type="text" value={on} onChange={(e) => setOn(e.target.value)} dir="auto" />
          </label>
          <label className="field">{t("validation.checkOff")}
            <input type="text" value={off} onChange={(e) => setOff(e.target.value)} dir="auto" />
          </label>
          {checkBad ? <p role="alert">{t("validation.checkSame")}</p> : null}
        </>
      ) : (
        <>
          <p className="muted">{t("validation.hint", { range: label })}</p>
          <label className="field">{t("validation.items")}
            <textarea rows={6} value={text} onChange={(e) => setText(e.target.value)} dir="auto" />
          </label>
          {bad ? <p role="alert">{t("validation.bad")}</p> : null}
          <label className="field"><input type="checkbox" checked={allowBlank} onChange={(e) => setAllowBlank(e.target.checked)} /> {t("validation.allowBlank")}</label>
          <label className="field">{t("validation.message")}
            <input type="text" value={message} onChange={(e) => setMessage(e.target.value)} dir="auto" placeholder={t("validation.messagePlaceholder")} />
          </label>
        </>
      )}
      <div className="op-row">
        <Button onClick={() => run(rule)} disabled={busy || (mode === "check" ? checkBad : bad || items.length === 0)}>{mode === "check" ? t("validation.checkApply") : t("validation.apply")}</Button>
        <Button onClick={() => run(null)} disabled={busy || !here}>{t("validation.remove")}</Button>
      </div>
      {here?.source ? <p className="muted">{t("validation.fromCells", { source: here.source })}</p> : null}
    </section>
  );
}
