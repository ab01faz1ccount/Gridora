// A link was typed into a cell: offer to read its price. If the page does not say toman or rial, ask.
import type { SheetMeta } from "@contracts";
import { useState } from "react";
import { errorKey } from "@/api/errors";
import { Button } from "@/components/Button";
import { Dialog } from "@/components/Dialog";
import type { WorkbookEditor } from "@/grid/editing";
import { useT } from "@/i18n";
import { addPriceLink } from "./priceActions";
import { unknownUnitAmount, type PriceUnit } from "./priceApi";

export interface Pending { r: number; c: number; url: string }

interface Props {
  pending: Pending;
  editor: WorkbookEditor;
  sheet: SheetMeta;
  /** Keep the address as plain text instead. */
  onKeepText: (p: Pending) => void;
  onDone: () => void;
}

export function PriceDialog({ pending, editor, sheet, onKeepText, onDone }: Props) {
  const t = useT();
  const [busy, setBusy] = useState(false);
  const [amount, setAmount] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const go = async (unit: PriceUnit | null) => {
    setBusy(true);
    setError(null);
    try {
      await addPriceLink(editor, sheet.id, pending, unit);
      onDone();
    } catch (e) {
      const unknown = unknownUnitAmount(e);
      if (unknown !== null) setAmount(unknown);
      else setError(t(errorKey(e)));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Dialog title={t("price.askTitle")} onClose={onDone}>
      <p dir="ltr" className="muted" style={{ overflowWrap: "anywhere" }}>{pending.url}</p>
      {amount === null ? (
        <p>{t("price.askBody")}</p>
      ) : (
        <p>{t("price.unitBody", { amount })}</p>
      )}
      {error ? <p role="alert">{error}</p> : null}
      <div className="op-row">
        {amount === null ? (
          <>
            <Button variant="primary" disabled={busy} onClick={() => void go(null)}>{busy ? t("price.reading") : t("price.read")}</Button>
            <Button disabled={busy} onClick={() => { onKeepText(pending); onDone(); }}>{t("price.keepText")}</Button>
          </>
        ) : (
          <>
            <Button variant="primary" disabled={busy} onClick={() => void go("toman")}>{t("price.toman")}</Button>
            <Button disabled={busy} onClick={() => void go("rial")}>{t("price.rial")}</Button>
          </>
        )}
      </div>
    </Dialog>
  );
}
