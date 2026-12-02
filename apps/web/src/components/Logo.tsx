import { useState } from "react";
import { useT } from "@/i18n";

/** The product name, as text. Set SHOW_IMAGE and drop a real logo at apps/web/public/brand/logo.svg to show it instead. */
export const LOGO_SRC = "/brand/logo.svg";
const SHOW_IMAGE = false;

export function Logo({ onClick, wordmark = true }: { onClick?: () => void; wordmark?: boolean }) {
  const t = useT();
  const [missing, setMissing] = useState(!SHOW_IMAGE);
  const inner = missing ? (
    wordmark ? <span className="logo-word">{t("app.name")}</span> : null
  ) : (
    <img className="logo-img" src={LOGO_SRC} alt={t("app.name")} onError={() => setMissing(true)} />
  );
  return onClick ? (
    <button type="button" className="logo" onClick={onClick} aria-label={t("nav.home")}>{inner}</button>
  ) : (
    <span className="logo">{inner}</span>
  );
}
