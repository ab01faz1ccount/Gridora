// Shapes, pictures and text boxes of a sheet as HTML laid over the printed table, each at its anchor cell.
import type { Shape } from "@/features/shapes/shapeApi";
import type { TextBox } from "@/features/textbox/textBoxApi";

export interface Frame {
  r0: number; c0: number; rows: number; cols: number;
  /** printed width of each column of the range */
  widths: readonly number[];
  /** printed height of each printed (not hidden) row, by row number */
  rowTops: ReadonlyMap<number, number>;
  /** left/top of the first cell (the row/column headings) */
  headW: number;
  headH: number;
}

const esc = (s: string): string => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

/** Where a cell starts, from the start edge and the top of the table; null when it is not printed. */
export function placeAt(f: Frame, r: number, c: number): { start: number; top: number } | null {
  if (c < f.c0 || c >= f.c0 + f.cols || r < f.r0 || r >= f.r0 + f.rows) return null;
  const top = f.rowTops.get(r);
  if (top === undefined) return null;
  let start = f.headW;
  for (let i = 0; i < c - f.c0; i++) start += f.widths[i] ?? 0;
  return { start, top: top + f.headH };
}

function drawing(s: Shape): string {
  const { w, h } = s;
  const p = s.width / 2;
  if (s.kind === "picture") return `<img src="${esc(s.data)}" alt="" style="inline-size:100%;block-size:100%;object-fit:fill">`;
  let inner: string;
  if (s.kind === "rect") inner = `<rect x="${p}" y="${p}" width="${Math.max(1, w - s.width)}" height="${Math.max(1, h - s.width)}" rx="3" fill="${s.fill}" stroke="${s.stroke}" stroke-width="${s.width}"/>`;
  else if (s.kind === "ellipse") inner = `<ellipse cx="${w / 2}" cy="${h / 2}" rx="${Math.max(1, w / 2 - p)}" ry="${Math.max(1, h / 2 - p)}" fill="${s.fill}" stroke="${s.stroke}" stroke-width="${s.width}"/>`;
  else {
    const arrow = s.kind === "arrow";
    inner = (arrow ? `<defs><marker id="ah-${esc(s.id)}" markerWidth="8" markerHeight="8" refX="6" refY="4" orient="auto" markerUnits="strokeWidth"><path d="M0 0L8 4L0 8z" fill="${s.stroke}"/></marker></defs>` : "")
      + `<line x1="${p}" y1="${h / 2}" x2="${w - p}" y2="${h / 2}" stroke="${s.stroke}" stroke-width="${s.width}" stroke-linecap="round"${arrow ? ` marker-end="url(#ah-${esc(s.id)})"` : ""}/>`;
  }
  return `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" style="display:block;overflow:visible">${inner}</svg>`;
}

/** HTML for the objects that fall inside the printed range ("" when there are none). */
export function objectsHtml(f: Frame, shapes: readonly Shape[], boxes: readonly TextBox[]): string {
  let out = "";
  for (const s of shapes) {
    const at = placeAt(f, s.r, s.c);
    if (!at) continue;
    out += `<div class="obj" style="top:${at.top + s.dy}px;inset-inline-start:${at.start + s.dx}px;inline-size:${s.w}px;block-size:${s.h}px">${drawing(s)}</div>`;
  }
  for (const b of boxes) {
    const at = placeAt(f, b.r, b.c);
    if (!at) continue;
    out += `<div class="obj box" style="top:${at.top + b.dy}px;inset-inline-start:${at.start + b.dx}px;inline-size:${b.w}px;block-size:${b.h}px;font-size:${b.size}px;color:${b.color};font-weight:${b.bold ? 700 : 400}">${esc(b.text).replace(/\n/g, "<br>")}</div>`;
  }
  return out;
}
