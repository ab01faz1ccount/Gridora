import { Button } from "@/components/Button";
import { EmptyState } from "@/components/Feedback";
import { useT } from "@/i18n";

/** Shown over a sheet with no data yet: what to do first, as ready buttons. It goes away on the first edit. */
export function EmptySheetHint({ onType, onTools, onImport, onClose }: {
  onType: () => void; onTools: () => void; onImport: () => void; onClose: () => void;
}) {
  const t = useT();
  return (
    <div className="gv-emptyhint" role="region" aria-label={t("emptySheet.title")}>
      <EmptyState icon="tables" title={t("emptySheet.title")} hint={t("emptySheet.hint")} action={(
        <div className="op-row">
          <Button variant="primary" onClick={onType}>{t("emptySheet.type")}</Button>
          <Button onClick={onTools}>{t("emptySheet.tools")}</Button>
          <Button onClick={onImport}>{t("emptySheet.import")}</Button>
          <Button onClick={onClose}>{t("emptySheet.close")}</Button>
        </div>
      )} />
    </div>
  );
}
