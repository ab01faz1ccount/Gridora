// Sparklines drawn inside their cells (over the grid, not intercepting the mouse).
import type { Cell } from "@contracts";
import { draw } from "./sparkModel";
import type { Sparkline } from "./sparkApi";

interface Props {
  items: Sparkline[];
  rtl: boolean;
  place: (r: number, c: number) => { top: number; start: number } | null;
  locate: (r: number, c: number) => { top: number; start: number };
  cellAt: (r: number, c: number) => Cell | undefined;
}

export const numberOf = (cell: Cell | undefined): number | null => {
  const v = cell?.v;
  return v && v.k === "num" && Number.isFinite(v.n) ? v.n : null;
};

export function SparklineLayer({ items, rtl, place, locate, cellAt }: Props) {
  return (
    <>
      {items.map((s) => {
        const at = place(s.r, s.c);
        if (!at) return null;
        const w = Math.abs(locate(s.r, s.c + 1).start - at.start), h = locate(s.r + 1, s.c).top - at.top;
        if (w < 8 || h < 8) return null;
        const values: (number | null)[] = [];
        for (let r = s.r0; r <= s.r1; r++) for (let c = s.c0; c <= s.c1; c++) values.push(numberOf(cellAt(r, c)));
        const d = draw(s.kind, values, w, h, rtl);
        return (
          <svg key={s.id} className="gv-spark" data-spark={s.id} aria-hidden="true" width={w} height={h} viewBox={`0 0 ${w} ${h}`}
            style={{ top: at.top, insetInlineStart: at.start, color: s.color }}>
            {d.path ? <path d={d.path} fill="none" stroke="currentColor" strokeWidth={1.5} strokeLinejoin="round" strokeLinecap="round" /> : null}
            {d.dot ? <circle cx={d.dot.x} cy={d.dot.y} r={2} fill="currentColor" /> : null}
            {d.marks.map((m, i) => <rect key={i} x={m.x} y={m.y} width={m.w} height={m.h} fill="currentColor" opacity={m.neg ? 0.55 : 1} />)}
          </svg>
        );
      })}
    </>
  );
}
