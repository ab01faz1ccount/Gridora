import { useId, useRef, type CSSProperties, type KeyboardEvent } from "react";
import { ICONS, type IconName } from "./icons";

export interface GooeyItem {
  key: string;
  label: string;
  icon: IconName;
  onClick: () => void;
  pressed?: boolean;
  disabled?: boolean;
  title?: string;
}

/** Height of the arc (px) the buttons bow along, and the number of px between two buttons. */
const BOW = 0; // a straight row; raise it to bow the buttons along an arc

/**
 * A round button that lets smaller round buttons ooze out along a gentle horizontal arc, like drops of liquid.
 * Plain circles on a layer under the icons run through a blur+threshold filter so touching circles melt together;
 * everything moves by transform only. Escape closes it; the buttons are real buttons.
 */
export function GooeyMenu({ items, open, onToggle, label, controlsId }: {
  items: GooeyItem[];
  open: boolean;
  onToggle: () => void;
  label: string;
  controlsId: string;
}) {
  const uid = useId();
  const toggle = useRef<HTMLButtonElement>(null);
  const n = items.length;
  const pos = (i: number) => {
    const t = n > 1 ? (i + 1) / (n + 1) : 0.5;
    return Math.round(Math.sin(Math.PI * t) * BOW * 10) / 10;
  };
  const style = (i: number) => ({ "--i": i + 1, "--n": n, "--y": `${pos(i)}px` }) as CSSProperties;

  function onKeyDown(e: KeyboardEvent) {
    if (e.key === "Escape" && open) {
      e.stopPropagation();
      onToggle();
      toggle.current?.focus();
    }
  }

  return (
    <div className="goo" data-open={open ? "true" : "false"} style={{ "--n": n } as CSSProperties} onKeyDown={onKeyDown}>
      <svg className="goo-defs" width="0" height="0" aria-hidden="true" focusable="false">
        <defs>
          <filter id={`${uid}-goo`} x="-20%" y="-60%" width="140%" height="220%" colorInterpolationFilters="sRGB">
            <feGaussianBlur in="SourceGraphic" stdDeviation="3" result="b" />
            <feColorMatrix in="b" mode="matrix" values="1 0 0 0 0  0 1 0 0 0  0 0 1 0 0  0 0 0 20 -9" />
          </filter>
          <filter id={`${uid}-goo-s`} x="-20%" y="-60%" width="140%" height="220%" colorInterpolationFilters="sRGB">
            <feGaussianBlur in="SourceGraphic" stdDeviation="2" result="b" />
            <feColorMatrix in="b" mode="matrix" values="1 0 0 0 0  0 1 0 0 0  0 0 1 0 0  0 0 0 18 -7" />
          </filter>
        </defs>
      </svg>
      <div className="goo-layer" aria-hidden="true" style={{ "--f": `url(#${uid}-goo)`, "--f-s": `url(#${uid}-goo-s)` } as CSSProperties}>
        <span className="goo-drop goo-drop-main" />
        {items.map((it, i) => <span key={it.key} className="goo-drop" style={style(i)} />)}
      </div>
      <button ref={toggle} type="button" className="goo-btn goo-main" aria-expanded={open} aria-controls={controlsId}
        aria-label={label} title={label} onClick={onToggle}>
        <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d={open ? ICONS.close : ICONS.menu} /></svg>
      </button>
      <div id={controlsId} className="goo-items" role="toolbar" aria-label={label} aria-hidden={!open}>
        {items.map((it, i) => (
          <button key={it.key} type="button" className="goo-btn goo-item" style={style(i)} tabIndex={open ? 0 : -1}
            aria-label={it.label} title={it.title ?? it.label} aria-pressed={it.pressed} disabled={it.disabled || !open}
            onClick={it.onClick}>
            <svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d={ICONS[it.icon]} /></svg>
          </button>
        ))}
      </div>
    </div>
  );
}
