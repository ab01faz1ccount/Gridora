import { useId } from "react";
import { useT } from "@/i18n";
import { useTheme } from "@/state/theme";

const RAYS = [0, 45, 90, 135, 180, 225, 270, 315];

/** A sun that turns into a moon: the rays shrink into the centre while a circle slides across and cuts a crescent. */
export function ThemeToggle() {
  const t = useT();
  const { theme, toggle } = useTheme();
  const maskId = useId();
  const label = theme === "dark" ? t("theme.toLight") : t("theme.toDark");
  return (
    <button type="button" className="theme-toggle" data-mode={theme} onClick={toggle} aria-label={label} title={label}>
      <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true" focusable="false">
        <mask id={maskId}>
          <rect x="0" y="0" width="24" height="24" fill="#fff" />
          <circle className="tt-cut" cx="18" cy="8" r="7" fill="#000" />
        </mask>
        <circle className="tt-sun" cx="12" cy="12" r="8" fill="currentColor" mask={`url(#${maskId})`} />
        <g className="tt-rays" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
          {RAYS.map((a) => (
            <line key={a} x1="12" y1="1.5" x2="12" y2="4" transform={`rotate(${a} 12 12)`} />
          ))}
        </g>
      </svg>
    </button>
  );
}
