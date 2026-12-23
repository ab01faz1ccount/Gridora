// Turns a range of a sheet into a printable HTML document: one table, scaled to the page, header row repeated.
import type { Cell, StyleInfo } from "@contracts";
import { columnLetters } from "@/grid/geometry";
import { cellDisplay, type DisplayPrefs } from "@/grid/cellText";
import { styleCss } from "@/grid/styles";
import type { Shape } from "@/features/shapes/shapeApi";
import type { TextBox } from "@/features/textbox/textBoxApi";
import { objectsHtml } from "./objectsHtml";
import { pageRule, planPage, type PageSetup } from "./pageSetup";

export interface PrintData {
  r0: number; c0: number; rows: number; cols: number;
  /** cells by "r:c" */
  cells: Map<string, Cell>;
  styles: Map<number, StyleInfo>;
  rtl: boolean;
  title: string;
  hiddenRows?: ReadonlySet<number>;
  rowHeights?: Readonly<Record<number, number>>;
  merges?: readonly { r0: number; c0: number; r1: number; c1: number }[];
  /** shapes, pictures and text boxes laid over the sheet */
  shapes?: readonly Shape[];
  boxes?: readonly TextBox[];
  /** the words of "Page 3 of 7" in the interface language */
  pageWord?: string;
  ofWord?: string;
}

const esc = (s: string): string => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const kebab = (k: string): string => k.replace(/[A-Z]/g, (m) => `-${m.toLowerCase()}`);

export function cssText(css: Record<string, string | number> | undefined): string {
  if (!css) return "";
  return Object.entries(css).map(([k, v]) => `${kebab(k)}:${typeof v === "number" && k === "fontSize" ? `${v}px` : String(v)}`).join(";");
}

const MIN_W = 56, MAX_W = 320, CHAR_W = 8, PAD = 18, ROW_H = 24;

/** A column as wide as its longest text (within limits), so that nothing is cut off on paper. */
export function columnWidths(d: PrintData, display: DisplayPrefs): number[] {
  const widths: number[] = Array.from({ length: d.cols }, () => MIN_W);
  for (const [key, cell] of d.cells) {
    const c = Number(key.split(":")[1]) - d.c0;
    if (c < 0 || c >= d.cols) continue;
    const text = cellDisplay(cell, display).text;
    const longest = Math.max(0, ...text.split("\n").map((l) => l.length));
    widths[c] = Math.min(MAX_W, Math.max(widths[c]!, longest * CHAR_W + PAD));
  }
  return widths;
}

export function buildSheetHtml(d: PrintData, setup: PageSetup, display: DisplayPrefs): { html: string; orientation: string; scale: number } {
  const widths = columnWidths(d, display);
  const headW = setup.headings ? 40 : 0;
  const rows: number[] = [];
  for (let r = d.r0; r < d.r0 + d.rows; r++) if (!d.hiddenRows?.has(r)) rows.push(r);
  const contentW = widths.reduce((a, b) => a + b, 0) + headW;
  const contentH = rows.reduce((a, r) => a + (d.rowHeights?.[r] ?? ROW_H), 0) + (setup.headings ? ROW_H : 0);
  const plan = planPage(setup, contentW, contentH);

  const covered = new Set<string>();
  const mergeAt = new Map<string, { rs: number; cs: number }>();
  for (const m of d.merges ?? []) {
    if (m.r1 < d.r0 || m.r0 >= d.r0 + d.rows || m.c1 < d.c0 || m.c0 >= d.c0 + d.cols) continue;
    mergeAt.set(`${m.r0}:${m.c0}`, { rs: m.r1 - m.r0 + 1, cs: m.c1 - m.c0 + 1 });
    for (let r = m.r0; r <= m.r1; r++) for (let c = m.c0; c <= m.c1; c++) if (r !== m.r0 || c !== m.c0) covered.add(`${r}:${c}`);
  }

  const border = setup.gridlines ? "1px solid #bbb" : "none";
  let body = "";
  rows.forEach((r) => {
    const h = d.rowHeights?.[r] ?? ROW_H;
    let tr = `<tr style="height:${h}px">`;
    if (setup.headings) tr += `<th class="h">${r + 1}</th>`;
    for (let c = d.c0; c < d.c0 + d.cols; c++) {
      const key = `${r}:${c}`;
      if (covered.has(key)) continue;
      const cell = d.cells.get(key);
      const disp = cellDisplay(cell, display);
      const own = cssText(styleCss(d.styles.get(cell?.s ?? 0)) as Record<string, string | number> | undefined);
      const m = mergeAt.get(key);
      const align = own.includes("text-align") ? "" : disp.kind === "num" || disp.kind === "date" ? "text-align:end;" : "";
      tr += `<td${m ? ` rowspan="${m.rs}" colspan="${m.cs}"` : ""} style="${align}${own}">${esc(disp.text).replace(/\n/g, "<br>")}</td>`;
    }
    body += tr + "</tr>";
  });
  const rowTops = new Map<number, number>();
  let y = 0;
  for (const r of rows) { rowTops.set(r, y); y += d.rowHeights?.[r] ?? ROW_H; }
  const over = objectsHtml(
    { r0: d.r0, c0: d.c0, rows: d.rows, cols: d.cols, widths, rowTops, headW, headH: setup.headings ? ROW_H : 0 },
    d.shapes ?? [], d.boxes ?? [],
  );
  const colgroup = (setup.headings ? `<col style="width:${headW}px">` : "") + widths.map((w) => `<col style="width:${w}px">`).join("");
  let head = "";
  if (setup.headings) {
    head = `<tr class="hr"><th class="h"></th>${widths.map((_w, i) => `<th class="h">${columnLetters(d.c0 + i)}</th>`).join("")}</tr>`;
  }
  // the first printed row goes to <thead> so that it is repeated on every page
  const cut = body.indexOf("</tr>") + 5;
  const repeated = setup.repeatHeader && rows.length > 1 ? body.slice(0, cut) : "";
  const tbody = repeated ? body.slice(cut) : body;
  const thead = head || repeated ? `<thead>${head}${repeated}</thead>` : "";
  const dir = d.rtl ? "rtl" : "ltr";
  const html = `<!doctype html><html dir="${dir}"><head><meta charset="utf-8"><title>${esc(d.title)}</title><style>
${pageRule(setup, plan, display.digits, d.pageWord ?? "Page", d.ofWord ?? "of")}
html, body { margin: 0; padding: 0; background: #fff; color: #000; }
body { font-family: Vazirmatn, Tahoma, Arial, sans-serif; font-size: 13px; }
.sheet { zoom: ${plan.scale}; position: relative; }
.obj { position: absolute; z-index: 2; }
.box { border: 1px solid #bfbfbf; padding: 4px 6px; box-sizing: border-box; overflow: hidden; white-space: pre-wrap; }
table { border-collapse: collapse; table-layout: fixed; inline-size: ${contentW}px; }
td, th { border: ${border}; padding: 2px 6px; overflow: hidden; text-overflow: clip; vertical-align: middle; white-space: pre-wrap; word-break: break-word; box-sizing: border-box; }
th.h { background: #eee; font-weight: 600; text-align: center; color: #333; border: 1px solid #bbb; }
tr { break-inside: avoid; page-break-inside: avoid; }
thead { display: table-header-group; }
@media print { * { -webkit-print-color-adjust: exact; print-color-adjust: exact; } }
</style></head><body><div class="sheet"><table><colgroup>${colgroup}</colgroup>${thead}<tbody>${tbody}</tbody></table>${over}</div></body></html>`;
  return { html, orientation: plan.orientation, scale: plan.scale };
}
