/** The two small dialogs of the sheet tabs: a new name, and the confirmation before a sheet is deleted. */
import { useState } from "react";
import { Button } from "@/components/Button";
import { useT } from "@/i18n";

export function SheetNamePanel({ current, onApply, onClose, copy }: {
  current: string; onApply: (name: string) => Promise<void>; onClose: () => void;
  /** the same dialog asks for the name of a copy: other title, hint and button */
  copy?: boolean;
}) {
  const t = useT();
  const [value, setValue] = useState(current);
  const [busy, setBusy] = useState(false);
  const name = value.trim();
  const valid = name !== "" && name.length <= 31 && !/[\\/?*[\]:]/.test(name);
  const run = () => {
    if (!valid || busy) return;
    setBusy(true);
    onApply(name).then(onClose, () => undefined).finally(() => setBusy(false));
  };
  return (
    <section className="panel" aria-labelledby="sheetname-title">
      <header className="panel-head">
        <h2 id="sheetname-title">{t(copy ? "sheet.copyTitle" : "sheet.renameTitle")}</h2>
        <Button onClick={onClose} aria-label={t("shell.panelClose")}>{t("shell.panelClose")}</Button>
      </header>
      <p className="muted">{t(copy ? "sheet.copyHint" : "sheet.renameHint")}</p>
      <label className="field">{t("sheet.nameLabel")}
        <input type="text" dir="auto" value={value} maxLength={31} autoFocus
          onFocus={(e) => e.currentTarget.select()}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); run(); } }} />
      </label>
      {!valid && value !== "" ? <p role="alert" className="muted">{t("sheet.nameRule")}</p> : null}
      <div className="op-row">
        <Button variant="primary" onClick={run} disabled={busy || !valid}>{t(copy ? "sheet.copyApply" : "sheet.renameApply")}</Button>
        <Button onClick={onClose}>{t("common.cancel")}</Button>
      </div>
    </section>
  );
}

export function SheetDeletePanel({ name, onApply, onClose }: {
  name: string; onApply: () => Promise<void>; onClose: () => void;
}) {
  const t = useT();
  const [busy, setBusy] = useState(false);
  const run = () => {
    setBusy(true);
    onApply().then(onClose, () => undefined).finally(() => setBusy(false));
  };
  return (
    <section className="panel" aria-labelledby="sheetdel-title">
      <header className="panel-head">
        <h2 id="sheetdel-title">{t("sheet.deleteTitle")}</h2>
        <Button onClick={onClose} aria-label={t("shell.panelClose")}>{t("shell.panelClose")}</Button>
      </header>
      <p>{t("sheet.deleteBody", { name })}</p>
      <div className="op-row">
        <Button variant="danger" onClick={run} disabled={busy}>{t("sheet.deleteConfirm")}</Button>
        <Button onClick={onClose} autoFocus>{t("common.cancel")}</Button>
      </div>
    </section>
  );
}
