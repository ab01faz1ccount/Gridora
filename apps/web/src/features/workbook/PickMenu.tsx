/** The list of a pick-from-list cell, opened from the arrow in the cell: choose one, nothing to type. */
import { useEffect, useRef } from "react";

interface Props {
  anchor: DOMRect;
  options: readonly string[];
  label: string;
  onPick: (option: string) => void;
  onClose: () => void;
}

export function PickMenu({ anchor, options, label, onPick, onClose }: Props) {
  const ref = useRef<HTMLUListElement>(null);
  useEffect(() => {
    ref.current?.querySelector<HTMLElement>("button")?.focus();
    const away = (e: PointerEvent) => { if (!ref.current?.contains(e.target as Node)) onClose(); };
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("pointerdown", away);
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("pointerdown", away); document.removeEventListener("keydown", key); };
  }, [onClose]);
  return (
    <ul ref={ref} className="wbs-pick-menu" role="listbox" aria-label={label} style={{ top: anchor.bottom + 2, insetInlineStart: Math.max(8, anchor.left - 120) }}>
      {options.map((o) => (
        <li key={o} role="option" aria-selected="false">
          <button type="button" onClick={() => onPick(o)} dir="auto">{o}</button>
        </li>
      ))}
    </ul>
  );
}
