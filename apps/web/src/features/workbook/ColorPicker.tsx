// A colour square that remembers the last colour chosen. One click applies that colour; a double click (or the
// Arrow-down key) opens a round palette: a hue ring, saturation and lightness bars, a hex box and swatches.
// Nothing is sent while dragging; "Apply" (or a swatch) sends the colour, closes, and becomes the square's colour.
import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { Button } from "@/components/Button";
import { useT } from "@/i18n";
import { hexToHsl, hslToHex, normalizeHex, type Hsl } from "./color";

/** The brand colours first, then a few plain ones for sheets. */
export const SWATCHES = ["#C7FF2E", "#96BF8A", "#0A0A0A", "#6F7780", "#C9D0D6", "#F7F7F1", "#E5484D", "#F5A524", "#FFE066", "#3B82F6", "#8B5CF6", "#FFFFFF"];

const DOUBLE_CLICK_MS = 260;

export function ColorPicker({ label, initial, onPick, disabled }: {
  label: string; initial: string; onPick: (hex: string) => void; disabled?: boolean;
}) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState(initial); // the last colour chosen
  const [hsl, setHsl] = useState<Hsl>(() => hexToHsl(initial));
  const [hexText, setHexText] = useState(initial);
  const wrap = useRef<HTMLDivElement>(null);
  const ring = useRef<HTMLDivElement>(null);
  const hex = hslToHex(hsl);

  useEffect(() => {
    if (!open) return;
    const down = (e: globalThis.PointerEvent) => {
      if (wrap.current && !wrap.current.contains(e.target as Node)) setOpen(false);
    };
    window.addEventListener("pointerdown", down);
    return () => window.removeEventListener("pointerdown", down);
  }, [open]);

  const change = (next: Hsl) => {
    setHsl(next);
    setHexText(hslToHex(next));
  };
  const hueFrom = (e: PointerEvent) => {
    const r = ring.current?.getBoundingClientRect();
    if (!r) return;
    const a = Math.atan2(e.clientY - (r.top + r.height / 2), e.clientX - (r.left + r.width / 2));
    change({ ...hsl, h: (a * 180 / Math.PI + 90 + 360) % 360 });
  };
  const choose = (h: string) => {
    setValue(h);
    onPick(h);
    setOpen(false);
  };
  // A single click applies the colour once it is clear no second click follows; a double click only opens the palette.
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const clickApply = (detail: number) => {
    window.clearTimeout(timer.current);
    if (detail === 0) onPick(value); // keyboard
    else if (detail === 1) timer.current = window.setTimeout(() => onPick(value), DOUBLE_CLICK_MS);
  };
  const openPalette = () => {
    window.clearTimeout(timer.current);
    setHsl(hexToHsl(value));
    setHexText(value);
    setOpen(true);
  };
  const onRingKey = (e: KeyboardEvent) => {
    const step = e.shiftKey ? 15 : 3;
    if (e.key === "ArrowRight" || e.key === "ArrowUp") change({ ...hsl, h: (hsl.h + step) % 360 });
    else if (e.key === "ArrowLeft" || e.key === "ArrowDown") change({ ...hsl, h: (hsl.h - step + 360) % 360 });
    else return;
    e.preventDefault();
  };
  const knob = { transform: `rotate(${hsl.h}deg) translateY(-72px)` };

  return (
    <div className="menu-wrap cp" ref={wrap}>
      <button type="button" className="cp-btn" disabled={disabled} aria-label={label} title={label} aria-haspopup="dialog" aria-expanded={open}
        onClick={(e) => clickApply(e.detail)}
        onDoubleClick={openPalette}
        onKeyDown={(e) => { if (e.key === "ArrowDown") { e.preventDefault(); openPalette(); } }}>
        <span className="cp-swatch" style={{ background: value }} />
      </button>
      {open ? (
        <div className="menu cp-pop" role="dialog" aria-label={label}>
          <div className="cp-wheel-wrap">
            <div ref={ring} className="cp-ring" role="slider" tabIndex={0} aria-label={t("color.hue")} aria-valuemin={0} aria-valuemax={360}
              aria-valuenow={Math.round(hsl.h)} onKeyDown={onRingKey}
              onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); hueFrom(e); }}
              onPointerMove={(e) => { if (e.buttons === 1) hueFrom(e); }}>
              <span className="cp-knob" style={knob} />
            </div>
            <div className="cp-center" style={{ background: hex }} aria-hidden="true" />
          </div>
          <label className="cp-bar">
            <span>{t("color.saturation")}</span>
            <input type="range" min={0} max={100} value={Math.round(hsl.s)} onChange={(e) => change({ ...hsl, s: Number(e.target.value) })}
              style={{ background: `linear-gradient(90deg, ${hslToHex({ ...hsl, s: 0 })}, ${hslToHex({ ...hsl, s: 100 })})` }} />
          </label>
          <label className="cp-bar">
            <span>{t("color.lightness")}</span>
            <input type="range" min={0} max={100} value={Math.round(hsl.l)} onChange={(e) => change({ ...hsl, l: Number(e.target.value) })}
              style={{ background: `linear-gradient(90deg, #000, ${hslToHex({ ...hsl, l: 50 })}, #fff)` }} />
          </label>
          <input className="cp-hex" dir="ltr" value={hexText} maxLength={7} aria-label={t("color.hex")}
            onChange={(e) => {
              setHexText(e.target.value);
              const n = normalizeHex(e.target.value);
              if (n) setHsl(hexToHsl(n));
            }} />
          <div className="cp-swatches" role="group" aria-label={t("color.swatches")}>
            {SWATCHES.map((c) => (
              <button key={c} type="button" className="cp-chip" style={{ background: c }} aria-label={c} title={c} onClick={() => choose(c)} />
            ))}
          </div>
          <div className="panel-actions">
            <Button variant="primary" onClick={() => choose(hex)}>{t("color.apply")}</Button>
            <Button onClick={() => setOpen(false)}>{t("common.cancel")}</Button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
