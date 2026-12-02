import { ICONS } from "@/components/icons";
import { useTheme } from "@/state/theme";
import { ThemeToggle } from "@/components/ThemeToggle";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useLogout, useSession } from "@/api/hooks";
import { Logo } from "@/components/Logo";
import { useT } from "@/i18n";
import { usePrefs, type Calendar, type Digits } from "@/state/prefs";
import { useUi } from "@/state/ui";
import { navigate } from "./router";

/** Digits, calendar, language and sign-out: rarely needed, so they live behind one small button. */
function PrefsMenu() {
  const t = useT();
  const prefs = usePrefs();
  const logout = useLogout();
  const theme = useTheme();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const down = (e: PointerEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    window.addEventListener("pointerdown", down);
    window.addEventListener("keydown", key);
    return () => {
      window.removeEventListener("pointerdown", down);
      window.removeEventListener("keydown", key);
    };
  }, [open]);
  return (
    <div className="menu-wrap" ref={ref}>
      <button type="button" className="nav-link" aria-haspopup="true" aria-expanded={open} onClick={() => setOpen(!open)}
        aria-label={t("nav.settings")} title={t("nav.settings")}>⚙</button>
      {open ? (
        <div className="menu" role="menu" aria-label={t("nav.settings")}>
          <label className="pref">
            {t("nav.digits")}
            <select value={prefs.digits} onChange={(e) => prefs.set({ digits: e.target.value as Digits })}>
              <option value="latin">{t("digits.latin")}</option>
              <option value="persian">{t("digits.persian")}</option>
              <option value="arabic">{t("digits.arabic")}</option>
            </select>
          </label>
          <label className="pref">
            {t("nav.calendar")}
            <select value={prefs.calendar} onChange={(e) => prefs.set({ calendar: e.target.value as Calendar })}>
              <option value="gregorian">{t("calendar.gregorian")}</option>
              <option value="jalali">{t("calendar.jalali")}</option>
              <option value="hijri">{t("calendar.hijri")}</option>
            </select>
          </label>
          <button type="button" className="nav-link" onClick={() => prefs.set({ locale: prefs.locale === "fa" ? "en" : "fa" })}
            aria-label={t("nav.language")}>{t("nav.otherLanguage")}</button>
          <button type="button" className="nav-link" onClick={theme.toggle}>
            {theme.theme === "dark" ? t("theme.toLight") : t("theme.toDark")}
          </button>
          <hr />
          <button type="button" className="nav-link" onClick={() => logout.mutate()}>{t("nav.logout")}</button>
        </div>
      ) : null}
    </div>
  );
}

/**
 * The slim top bar. Logo (a slot for the real one) at the start; at the end: home, change password, settings.
 * The sheet gets all the remaining height, so this stays one thin row.
 */
export function Shell({ children, wide = false }: { children: ReactNode; wide?: boolean }) {
  const t = useT();
  const session = useSession();
  const impl = useUi((s) => s.implementation);
  const stub = impl.engine === "stub" || impl.dataops === "stub";

  return (
    <>
      <header className="topbar">
        <Logo onClick={() => navigate("/home")} />
        {stub ? (
          <span className="badge" title={t("app.stubBadgeHint")}>
            {t("app.stubBadge")}
          </span>
        ) : null}
        <span className="spacer" />
        {session.data ? (
          <>
            <a href="/home" className="nav-link" onClick={(e) => { e.preventDefault(); navigate("/home"); }}>
              <svg className="nav-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d={ICONS.home} /></svg>
              {t("nav.home")}
            </a>
            <a href="/account" className="nav-link" onClick={(e) => { e.preventDefault(); navigate("/account"); }}>
              {t("nav.changePassword")}
            </a>
          </>
        ) : null}
        <ThemeToggle />
        <PrefsMenu />
      </header>
      <main className={wide ? "content content-wide" : "content"}>{children}</main>
    </>
  );
}
