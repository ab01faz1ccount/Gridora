import { ICONS, type IconName } from "./icons";

/** A stroke icon from the shared set. Decorative unless `label` is given. */
export function Icon({ name, label, className }: { name: IconName; label?: string; className?: string }) {
  return (
    <svg viewBox="0 0 24 24" className={className ? `ico ${className}` : "ico"} role={label ? "img" : undefined} aria-label={label}
      aria-hidden={label ? undefined : true} focusable="false">
      <path d={ICONS[name]} />
    </svg>
  );
}
