/** The list of a pick-from-list cell, opened next to the cell: by the arrow or with Enter; arrows move, Enter picks. */
import { useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from "react";

interface Props {
  anchor: DOMRect; // the cell
  options: readonly string[];
  value: string; // what the cell holds: the list starts there
  label: string;
  onPick: (option: string) => void;
  onClose: (refocus: boolean) => void; // false after a click elsewhere: the focus is already where the person put it
}

export function PickMenu({ anchor, options, value, label, onPick, onClose }: Props) {
  const ref = useRef<HTMLUListElement>(null);
  const [place, setPlace] = useState<{ top: number; insetInlineStart: number }>({ top: anchor.bottom + 2, insetInlineStart: 8 });
  // next to the cell, on the side text starts from; above it when there is no room below
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const { clientWidth, clientHeight } = document.documentElement;
    const { offsetWidth: w, offsetHeight: h } = el;
    const start = getComputedStyle(el).direction === "rtl" ? clientWidth - anchor.right : anchor.left;
    const below = anchor.bottom + 2;
    setPlace({
      top: below + h > clientHeight - 8 && anchor.top - h - 2 > 8 ? anchor.top - h - 2 : below,
      insetInlineStart: Math.max(8, Math.min(start, clientWidth - w - 8)),
    });
  }, [anchor, options]);
  const buttons = () => [...(ref.current?.querySelectorAll<HTMLButtonElement>("button") ?? [])];
  const first = useRef(Math.max(0, options.indexOf(value)));
  useEffect(() => { buttons()[first.current]?.focus(); }, []);
  useEffect(() => {
    const away = (e: PointerEvent) => { if (!ref.current?.contains(e.target as Node)) onClose(false); };
    document.addEventListener("pointerdown", away);
    return () => document.removeEventListener("pointerdown", away);
  }, [onClose]);
  const onKeyDown = (e: ReactKeyboardEvent) => {
    const all = buttons();
    const at = all.indexOf(document.activeElement as HTMLButtonElement);
    const to = e.key === "ArrowDown" ? (at + 1) % all.length : e.key === "ArrowUp" ? (at - 1 + all.length) % all.length
      : e.key === "Home" ? 0 : e.key === "End" ? all.length - 1 : -1;
    if (to >= 0) {
      e.preventDefault();
      all[to]?.focus();
    } else if (e.key === "Escape" || e.key === "Tab") {
      e.preventDefault();
      e.stopPropagation();
      onClose(true);
    }
  };
  return (
    <ul ref={ref} className="wbs-pick-menu" role="listbox" aria-label={label} onKeyDown={onKeyDown}
      style={{ ...place, minInlineSize: Math.max(140, anchor.width) }}>
      {options.map((o) => (
        <li key={o} role="option" aria-selected={o === value}>
          <button type="button" onClick={() => onPick(o)} onPointerMove={(e) => e.currentTarget.focus()} dir="auto">{o}</button>
        </li>
      ))}
    </ul>
  );
}
