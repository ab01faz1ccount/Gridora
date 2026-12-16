// "Price from a link": every cell of the sheet that gets its price from a web address, with one button to update them all.
import { EmptyState } from "@/components/Feedback";
import type { SheetMeta } from "@contracts";
import { useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { errorKey, reasonKey } from "@/api/errors";
import { Button } from "@/components/Button";
import { cellAddress } from "@/features/explain/ExplainPanel";
import type { WorkbookEditor } from "@/grid/editing";
import { useT } from "@/i18n";
import { useUi } from "@/state/ui";
import { refreshPrices } from "./priceActions";
import { removePriceLink, type PriceLink, type RefreshItem } from "./priceApi";

interface Props {
  editor: WorkbookEditor;
  sheet: SheetMeta;
  links: Map<string, PriceLink>;
  onClose: () => void;
}

export function PricePanel({ editor, sheet, links, onClose }: Props) {
  const t = useT();
  const qc = useQueryClient();
  const push = useUi((s) => s.pushToast);
  const [busy, setBusy] = useState(false);
  const [report, setReport] = useState<RefreshItem[] | null>(null);
  const list = [...links.values()].sort((a, b) => a.r - b.r || a.c - b.c);
  const again = () => void qc.invalidateQueries({ queryKey: ["price-links"] });

  const update = async () => {
    setBusy(true);
    try {
      const res = await refreshPrices(editor, sheet.id);
      setReport(res.items);
      const bad = res.items.filter((i) => !i.ok).length;
      push("info", t("price.updated", { ok: res.items.length - bad, bad }));
      again();
    } catch (e) {
      push("error", t(errorKey(e)));
    } finally {
      setBusy(false);
    }
  };
  const forget = async (l: PriceLink) => {
    try {
      await removePriceLink(editor.workbookId, sheet.id, l.r, l.c);
      again();
    } catch (e) {
      push("error", t(errorKey(e)));
    }
  };
  const why = (l: PriceLink) => {
    const item = report?.find((i) => i.r === l.r && i.c === l.c && !i.ok);
    return item?.error ? t(reasonKey(item.error)) : null;
  };

  return (
    <section className="panel" aria-labelledby="price-title">
      <header className="panel-head">
        <h2 id="price-title">{t("price.title")}</h2>
        <Button onClick={onClose}>{t("shell.panelClose")}</Button>
      </header>
      <p className="muted">{t("price.help")}</p>
      <div className="op-row">
        <Button variant="primary" onClick={() => void update()} disabled={busy || list.length === 0}>{busy ? t("price.updating") : t("price.update")}</Button>
      </div>
      {list.length === 0 ? <EmptyState icon="fx" title={t("price.none")} hint={t("empty.priceHint")} /> : (
        <ul className="price-list">
          {list.map((l) => (
            <li key={`${l.r}:${l.c}`}>
              <strong>{cellAddress(l.r, l.c)}</strong>{" "}
              {l.price !== null ? <span>{new Intl.NumberFormat("fa-IR").format(l.price)} {t("price.rialShort")}</span> : null}
              <div dir="ltr" className="muted" style={{ overflowWrap: "anywhere" }}>{l.url}</div>
              {why(l) ? <div role="alert">{why(l)}</div> : null}
              <Button onClick={() => void forget(l)}>{t("price.forget")}</Button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
