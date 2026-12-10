import { createPortal } from "react-dom";
import { useEffect, useRef, type KeyboardEvent, type ReactNode } from "react";

const FOCUSABLE =
  'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [href], [tabindex]:not([tabindex="-1"])';

/**
 * A panel (operations, charts, tools ...) as a popup in the middle of the screen. `below` is a second popup that
 * opens under the first one (e.g. the charts made so far, the tools already used). Esc or a click on the dim
 * backdrop closes everything; Tab stays inside.
 */
export function PanelModal({ label, belowLabel, onClose, children, below, wide = false }: {
  label: string;
  belowLabel?: string;
  onClose: () => void;
  children: ReactNode;
  below?: ReactNode;
  wide?: boolean;
}) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    const el = ref.current?.querySelector<HTMLElement>("[data-autofocus]") ?? ref.current?.querySelector<HTMLElement>(FOCUSABLE);
    el?.focus();
    if (el instanceof HTMLInputElement && el.type !== "checkbox" && el.type !== "radio") el.setSelectionRange(el.value.length, el.value.length);
    return () => opener?.focus();
  }, []);

  function onKeyDown(e: KeyboardEvent<HTMLDivElement>) {
    if (e.key === "Escape") {
      e.stopPropagation();
      onClose();
      return;
    }
    if (e.key !== "Tab" || !ref.current) return;
    const items = Array.from(ref.current.querySelectorAll<HTMLElement>(FOCUSABLE));
    const first = items[0];
    const last = items[items.length - 1];
    if (!first || !last) return;
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  }

  // rendered on <body>: a parent with transform/filter/animation would otherwise become the "screen" of position:fixed
  return createPortal(
    <div className="overlay popup-overlay" onPointerDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div ref={ref} className="popup-stack" onKeyDown={onKeyDown}>
        <div className={wide ? "popup popup-wide" : "popup"} role="dialog" aria-modal="true" aria-label={label}>{children}</div>
        {below ? <div className="popup popup-below" role="region" aria-label={belowLabel ?? label}>{below}</div> : null}
      </div>
    </div>,
    document.body,
  );
}
