// Asked when cells copied in this sheet are pasted: what should come along.
import { useState } from "react";
import { PanelModal } from "@/components/PanelModal";
import { Button } from "@/components/Button";
import { useT, type MessageKey } from "@/i18n";
import { MODES, writeMode, type PasteMode } from "./pasteMode";

export function PasteChoice({ onPick, onClose }: { onPick: (m: PasteMode) => void; onClose: () => void }) {
  const t = useT();
  const [remember, setRemember] = useState(false);
  const pick = (m: PasteMode) => {
    if (remember) writeMode(m);
    onPick(m);
  };
  return (
    <PanelModal label={t("paste.title")} onClose={onClose}>
      <section className="panel" aria-labelledby="paste-title">
        <h2 id="paste-title">{t("paste.title")}</h2>
        <p className="muted">{t("paste.help")}</p>
        <div className="op-col">
          {MODES.map((m, i) => (
            <Button key={m} data-autofocus={i === 0 ? "" : undefined} onClick={() => pick(m)}>
              {t(`paste.${m}` as MessageKey)}
            </Button>
          ))}
        </div>
        <label><input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} /> {t("paste.remember")}</label>
        <p className="muted">{t("paste.reset")}</p>
      </section>
    </PanelModal>
  );
}
