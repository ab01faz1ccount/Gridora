// The shapes and pictures of a sheet, drawn over the cells: drag to move, drag the corner to resize.
import { Icon } from "@/components/Icon";
import { useRef, useState, type PointerEvent as RPointerEvent } from "react";
import { useT } from "@/i18n";
import { FILLS, fit, MIN, STROKES, type Shape } from "./shapeApi";

interface Props {
  shapes: Shape[];
  rtl: boolean;
  selected: string | null;
  place: (r: number, c: number) => { top: number; start: number } | null;
  onSelect: (id: string | null) => void;
  onChange: (next: Shape[]) => void;
}

function Drawing({ s, label }: { s: Shape; label: string }) {
  const { w, h } = s;
  const p = s.width / 2;
  if (s.kind === "picture") return <img src={s.data} alt={label} draggable={false} style={{ inlineSize: "100%", blockSize: "100%", objectFit: "fill" }} />;
  return (
    <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} style={{ display: "block", overflow: "visible" }} aria-hidden="true">
      {s.kind === "rect" ? <rect x={p} y={p} width={Math.max(1, w - s.width)} height={Math.max(1, h - s.width)} rx={3} fill={s.fill} stroke={s.stroke} strokeWidth={s.width} /> : null}
      {s.kind === "ellipse" ? <ellipse cx={w / 2} cy={h / 2} rx={Math.max(1, w / 2 - p)} ry={Math.max(1, h / 2 - p)} fill={s.fill} stroke={s.stroke} strokeWidth={s.width} /> : null}
      {s.kind === "line" || s.kind === "arrow" ? (
        <>
          {s.kind === "arrow" ? (
            <defs><marker id={`ah-${s.id}`} markerWidth="8" markerHeight="8" refX="6" refY="4" orient="auto" markerUnits="strokeWidth">
              <path d="M0 0L8 4L0 8z" fill={s.stroke} /></marker></defs>
          ) : null}
          <line x1={p} y1={h / 2} x2={w - p} y2={h / 2} stroke={s.stroke} strokeWidth={s.width} strokeLinecap="round"
            markerEnd={s.kind === "arrow" ? `url(#ah-${s.id})` : undefined} />
        </>
      ) : null}
    </svg>
  );
}

export function ShapeLayer({ shapes, rtl, selected, place, onSelect, onChange }: Props) {
  const t = useT();
  const drag = useRef<{ id: string; mode: "move" | "size"; x: number; y: number; shape: Shape } | null>(null);
  const [live, setLive] = useState<Shape | null>(null);
  const sign = rtl ? -1 : 1;
  const update = (s: Shape) => onChange(shapes.map((x) => (x.id === s.id ? fit(s) : x)));
  const down = (s: Shape, mode: "move" | "size") => (e: RPointerEvent) => {
    e.stopPropagation();
    onSelect(s.id);
    drag.current = { id: s.id, mode, x: e.clientX, y: e.clientY, shape: s };
    (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
  };
  const move = (e: RPointerEvent) => {
    const d = drag.current;
    if (!d) return;
    const mx = (e.clientX - d.x) * sign, my = e.clientY - d.y;
    setLive(d.mode === "move" ? { ...d.shape, dx: d.shape.dx + mx, dy: d.shape.dy + my }
      : { ...d.shape, w: Math.max(MIN, d.shape.w + mx), h: Math.max(MIN, d.shape.h + my) });
  };
  const up = () => {
    if (drag.current && live) update(live);
    drag.current = null;
    setLive(null);
  };
  return (
    <>
      {shapes.map((stored) => {
        const s = live && live.id === stored.id ? live : stored;
        const at = place(s.r, s.c);
        if (!at) return null;
        const on = selected === s.id;
        const paints = s.kind !== "picture";
        return (
          <div key={s.id} className={`gv-shape${on ? " is-selected" : ""}`} data-shape={s.id} data-kind={s.kind}
            style={{ top: at.top + s.dy, insetInlineStart: at.start + s.dx, inlineSize: s.w, blockSize: s.h }}
            onPointerDown={down(s, "move")} onPointerMove={move} onPointerUp={up}
            onKeyDown={(e) => { if (e.key === "Delete" || e.key === "Backspace") { onChange(shapes.filter((x) => x.id !== s.id)); onSelect(null); } }}
            tabIndex={0} role="img" aria-label={t(`shapes.kind.${s.kind}` as never)}>
            <Drawing s={s} label={t("shapes.kind.picture")} />
            {on ? (
              <>
                <div className="gv-textbox-bar" onPointerDown={(e) => e.stopPropagation()}>
                  {paints && s.kind !== "line" && s.kind !== "arrow" ? FILLS.map((c) => (
                    <button key={c} type="button" className="gv-textbox-swatch" aria-label={`${t("shapes.fill")} ${c}`} aria-pressed={s.fill === c}
                      style={{ background: c === "none" ? "repeating-linear-gradient(45deg,#fff 0 3px,#ccc 3px 6px)" : c }} onClick={() => update({ ...s, fill: c })} />
                  )) : null}
                  {paints ? STROKES.map((c) => (
                    <button key={c} type="button" className="gv-textbox-swatch" aria-label={`${t("shapes.stroke")} ${c}`} aria-pressed={s.stroke === c}
                      style={{ background: c, borderRadius: 9 }} onClick={() => update({ ...s, stroke: c })} />
                  )) : null}
                  {paints ? (
                    <>
                      <button type="button" aria-label={t("shapes.thinner")} onClick={() => update({ ...s, width: Math.max(1, s.width - 1) })}><Icon name="minus" /></button>
                      <button type="button" aria-label={t("shapes.thicker")} onClick={() => update({ ...s, width: Math.min(12, s.width + 1) })}><Icon name="plus" /></button>
                    </>
                  ) : null}
                  <button type="button" aria-label={t("shapes.delete")} onClick={() => { onChange(shapes.filter((x) => x.id !== s.id)); onSelect(null); }}><Icon name="trash" /></button>
                </div>
                <div className="gv-textbox-grip" onPointerDown={down(s, "size")} onPointerMove={move} onPointerUp={up} />
              </>
            ) : null}
          </div>
        );
      })}
    </>
  );
}
