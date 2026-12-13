import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

export type MenuEntry =
  | { kind: "item"; id: string; label: string; hint?: string; disabled?: boolean; danger?: boolean; onSelect: () => void }
  | { kind: "sep"; id: string }
  | { kind: "heading"; id: string; label: string };

interface Props {
  /** Where the menu opens, in viewport pixels (a click point, or the corner of the active cell). */
  x: number;
  y: number;
  label: string;
  entries: readonly MenuEntry[];
  onClose: () => void;
}

const EDGE = 8;

/**
 * A menu at a point: opens where it was asked for, flips and clamps to stay on screen, moves with the arrow keys
 * (Home/End too), runs an item with Enter/Space/click and closes with Esc, Tab or a click anywhere else.
 * Focus goes back to where it was before the menu opened.
 */
export function ContextMenu({ x, y, label, entries, onClose }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const opener = useRef<HTMLElement | null>(document.activeElement as HTMLElement | null);
  const [at, setAt] = useState({ left: x, top: y });

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const { width, height } = el.getBoundingClientRect();
    const left = x + width + EDGE > window.innerWidth ? Math.max(EDGE, x - width) : x;
    const top = y + height + EDGE > window.innerHeight ? Math.max(EDGE, y - height) : y;
    setAt({ left, top });
  }, [x, y, entries]);

  const buttons = () => Array.from(ref.current?.querySelectorAll<HTMLButtonElement>("button:not(:disabled)") ?? []);
  useEffect(() => {
    buttons()[0]?.focus({ preventScroll: true });
    const away = (e: Event) => { if (!ref.current?.contains(e.target as Node)) onClose(); };
    const close = () => onClose();
    document.addEventListener("pointerdown", away, true);
    document.addEventListener("contextmenu", away, true);
    window.addEventListener("blur", close);
    window.addEventListener("resize", close);
    window.addEventListener("scroll", close, true);
    return () => {
      document.removeEventListener("pointerdown", away, true);
      document.removeEventListener("contextmenu", away, true);
      window.removeEventListener("blur", close);
      window.removeEventListener("resize", close);
      window.removeEventListener("scroll", close, true);
    };
  }, [onClose]);

  const finish = (then?: () => void) => {
    onClose();
    opener.current?.focus?.({ preventScroll: true });
    then?.();
  };
  const onKeyDown = (e: React.KeyboardEvent) => {
    const list = buttons();
    const i = list.indexOf(document.activeElement as HTMLButtonElement);
    const go = (n: number) => { e.preventDefault(); list[(n + list.length) % list.length]?.focus(); };
    if (e.key === "ArrowDown") go(i + 1);
    else if (e.key === "ArrowUp") go(i < 0 ? list.length - 1 : i - 1);
    else if (e.key === "Home") go(0);
    else if (e.key === "End") go(list.length - 1);
    else if (e.key === "Escape" || e.key === "Tab") { e.preventDefault(); e.stopPropagation(); finish(); }
  };

  return createPortal(
    <div ref={ref} className="menu-list ctx-menu" role="menu" aria-label={label} style={{ left: at.left, top: at.top }} onKeyDown={onKeyDown}
      onContextMenu={(e) => e.preventDefault()}>
      {entries.map((m) =>
        m.kind === "sep" ? <hr key={m.id} className="menu-sep" role="separator" />
        : m.kind === "heading" ? <div key={m.id} className="menu-heading" role="presentation">{m.label}</div>
        : (
          <button key={m.id} type="button" role="menuitem" className={"menu-item" + (m.danger ? " menu-item-danger" : "")}
            disabled={m.disabled} onClick={() => finish(m.onSelect)}>
            <span className="menu-item-label" dir="auto">{m.label}</span>
            {m.hint ? <span className="kbd">{m.hint}</span> : null}
          </button>
        ),
      )}
    </div>,
    document.body,
  );
}
