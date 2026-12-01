import { useState } from "react";
import { useT } from "@/i18n";

/**
 * The product mark. Drop the real logo at apps/web/public/brand/logo.svg (or .png via LOGO_SRC) and it is shown
 * everywhere this component is used; until then a lime tile and the name stand in.
 */
export const LOGO_SRC = "/brand/logo.svg";
const MARK = "G"; // the stand-in tile until a real logo file exists

export function Logo({ onClick, wordmark = true }: { onClick?: () => void; wordmark?: boolean }) {
  const t = useT();
  const [missing, setMissing] = useState(false);
  const inner = missing ? (
    <>
      <span className="logo-mark" aria-hidden="true">{MARK}</span>
      {wordmark ? <span className="logo-word">{t("app.name")}</span> : null}
    </>
  ) : (
    <img className="logo-img" src={LOGO_SRC} alt={t("app.name")} onError={() => setMissing(true)} />
  );
  return onClick ? (
    <button type="button" className="logo" onClick={onClick} aria-label={t("nav.home")}>{inner}</button>
  ) : (
    <span className="logo">{inner}</span>
  );
}
