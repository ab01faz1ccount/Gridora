// The text boxes of a sheet, drawn over the cells: drag to move, drag the corner to resize, double-click to type.
import { Icon } from "@/components/Icon";
import { useRef, useState, type PointerEvent as RPointerEvent } from "react";
import { useT } from "@/i18n";
import { COLORS, fit, MIN_H, MIN_W, type TextBox } from "./textBoxApi";

interface Props {
  boxes: TextBox[];
  rtl: boolean;
  selected: string | null;
  place: (r: number, c: number) => { top: number; start: number } | null;
  onSelect: (id: string | null) => void;
  onChange: (next: TextBox[]) => void;
  /** A right-click (or long touch) on a box: the page opens its menu at that point. */
  onContext?: (id: string, x: number, y: number) => void;
  /** Asks a box to start typing (from its menu); a new `n` asks again. */
  typingRequest?: { id: string; n: number } | null;
}

export function TextBoxLayer({ boxes, rtl, selected, place, onSelect, onChange, onContext, typingRequest }: Props) {
  const t = useT();
  const [typing, setTyping] = useState<string | null>(null);
  const drag = useRef<{ id: string; mode: "move" | "size"; x: number; y: number; box: TextBox } | null>(null);
  const [live, setLive] = useState<TextBox | null>(null); // the box being dragged, before it is saved
  const sign = rtl ? -1 : 1;
  const [seenRequest, setSeenRequest] = useState(typingRequest);
  if (typingRequest !== seenRequest) {
    setSeenRequest(typingRequest);
    if (typingRequest) setTyping(typingRequest.id);
  }

  const update = (b: TextBox) => onChange(boxes.map((x) => (x.id === b.id ? fit(b) : x)));
  const down = (b: TextBox, mode: "move" | "size") => (e: RPointerEvent) => {
    e.stopPropagation();
    onSelect(b.id);
    if (typing === b.id && mode === "move") return;
    drag.current = { id: b.id, mode, x: e.clientX, y: e.clientY, box: b };
    (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId); // not in every test DOM
  };
  const move = (e: RPointerEvent) => {
    const d = drag.current;
    if (!d) return;
    const mx = (e.clientX - d.x) * sign, my = e.clientY - d.y;
    setLive(d.mode === "move" ? { ...d.box, dx: d.box.dx + mx, dy: d.box.dy + my } : { ...d.box, w: Math.max(MIN_W, d.box.w + mx), h: Math.max(MIN_H, d.box.h + my) });
  };
  const up = () => {
    if (drag.current && live) update(live);
    drag.current = null;
    setLive(null);
  };

  return (
    <>
      {boxes.map((stored) => {
        const b = live && live.id === stored.id ? live : stored;
        const at = place(b.r, b.c);
        if (!at) return null;
        const on = selected === b.id;
        return (
          <div key={b.id} className={`gv-textbox${on ? " is-selected" : ""}`} data-textbox={b.id}
            style={{ top: at.top + b.dy, insetInlineStart: at.start + b.dx, inlineSize: b.w, blockSize: b.h, color: b.color, fontSize: b.size, fontWeight: b.bold ? 700 : 400 }}
            onPointerDown={down(b, "move")} onPointerMove={move} onPointerUp={up}
            onContextMenu={(e) => { if (!onContext) return; e.preventDefault(); onSelect(b.id); onContext(b.id, e.clientX, e.clientY); }}
            onDoubleClick={(e) => { e.stopPropagation(); setTyping(b.id); }}>
            {typing === b.id ? (
              <textarea autoFocus dir="auto" className="gv-textbox-input" value={b.text} aria-label={t("textbox.label")}
                onChange={(e) => update({ ...b, text: e.target.value })}
                onBlur={() => setTyping(null)}
                onPointerDown={(e) => e.stopPropagation()}
                onKeyDown={(e) => { e.stopPropagation(); if (e.key === "Escape") setTyping(null); }} />
            ) : (
              <div className="gv-textbox-text" dir="auto">{b.text || <span className="muted">{t("textbox.empty")}</span>}</div>
            )}
            {on ? (
              <>
                <div className="gv-textbox-bar" onPointerDown={(e) => e.stopPropagation()}>
                  <button type="button" aria-label={t("textbox.smaller")} onClick={() => update({ ...b, size: b.size - 2 })}>{t("textbox.smallerMark")}</button>
                  <button type="button" aria-label={t("textbox.larger")} onClick={() => update({ ...b, size: b.size + 2 })}>{t("textbox.largerMark")}</button>
                  <button type="button" aria-label={t("textbox.bold")} aria-pressed={b.bold} onClick={() => update({ ...b, bold: !b.bold })}><b>{t("textbox.boldMark")}</b></button>
                  {COLORS.map((c) => (
                    <button key={c} type="button" className="gv-textbox-swatch" style={{ background: c }} aria-label={c} aria-pressed={b.color === c} onClick={() => update({ ...b, color: c })} />
                  ))}
                  <button type="button" aria-label={t("textbox.delete")} onClick={() => { onChange(boxes.filter((x) => x.id !== b.id)); onSelect(null); }}><Icon name="trash" /></button>
                </div>
                <div className="gv-textbox-grip" onPointerDown={down(b, "size")} onPointerMove={move} onPointerUp={up} />
              </>
            ) : null}
          </div>
        );
      })}
    </>
  );
}
