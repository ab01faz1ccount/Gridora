// Selection state and keyboard navigation as pure functions (no DOM): easy to test in LTR and RTL.
export interface Pos {
  r: number;
  c: number;
}
export interface Selection {
  active: Pos; // the cell with the cursor
  anchor: Pos; // other corner of the range (equals active when only one cell)
  focus: Pos; // moving corner when extending with Shift
  /** ranges chosen earlier and kept with Ctrl+click; the range above (anchor..focus) is the last one */
  extra?: RangeBounds[];
}

export interface Dims {
  rowCount: number;
  colCount: number;
  /** last row/column that holds data (End goes there); default: the last one of the grid */
  lastRow?: number;
  lastCol?: number;
  pageRows: number;
  rtl: boolean; // sheet direction: ArrowLeft means "next column" in an RTL sheet
}

export const single = (p: Pos): Selection => ({ active: p, anchor: p, focus: p });

const clamp = (v: number, lo: number, hi: number) => Math.min(Math.max(v, lo), hi);

export function clampPos(p: Pos, d: Dims): Pos {
  return { r: clamp(p.r, 0, Math.max(0, d.rowCount - 1)), c: clamp(p.c, 0, Math.max(0, d.colCount - 1)) };
}

export interface KeyInfo {
  key: string;
  shift?: boolean;
  ctrl?: boolean; // ctrl or meta
}

/** Returns the new selection, or null when the key is not a navigation key. */
export function navigate(sel: Selection, k: KeyInfo, d: Dims): Selection | null {
  const from = k.shift ? sel.focus : sel.active;
  let to: Pos;
  const dc = (visual: -1 | 1) => (d.rtl ? -visual : visual); // visual left/right -> logical column step
  switch (k.key) {
    case "ArrowUp": to = { r: from.r - 1, c: from.c }; break;
    case "ArrowDown": to = { r: from.r + 1, c: from.c }; break;
    case "ArrowLeft": to = { r: from.r, c: from.c + dc(-1) }; break;
    case "ArrowRight": to = { r: from.r, c: from.c + dc(1) }; break;
    case "PageUp": to = { r: from.r - d.pageRows, c: from.c }; break;
    case "PageDown": to = { r: from.r + d.pageRows, c: from.c }; break;
    case "Home": to = k.ctrl ? { r: 0, c: 0 } : { r: from.r, c: 0 }; break;
    case "End": {
      const lastCol = d.lastCol ?? d.colCount - 1;
      to = k.ctrl ? { r: d.lastRow ?? d.rowCount - 1, c: lastCol } : { r: from.r, c: lastCol };
      break;
    }
    case "Tab": to = { r: sel.active.r, c: sel.active.c + (k.shift ? -1 : 1) }; break; // reading order, both directions
    case "Enter": to = { r: sel.active.r + (k.shift ? -1 : 1), c: sel.active.c }; break;
    default: return null;
  }
  const p = clampPos(to, d);
  if (k.key === "Tab" || k.key === "Enter") return single(p); // these never extend
  if (k.shift) return { ...sel, focus: p };
  return single(p);
}

export interface RangeBounds {
  r0: number;
  r1: number;
  c0: number;
  c1: number;
}
export function boundsOf(sel: Selection): RangeBounds {
  return {
    r0: Math.min(sel.anchor.r, sel.focus.r),
    r1: Math.max(sel.anchor.r, sel.focus.r),
    c0: Math.min(sel.anchor.c, sel.focus.c),
    c1: Math.max(sel.anchor.c, sel.focus.c),
  };
}
export const inRange = (b: RangeBounds, r: number, c: number) =>
  r >= b.r0 && r <= b.r1 && c >= b.c0 && c <= b.c1;

/** Every selected range: the ones kept with Ctrl, then the current one. */
export const allBounds = (sel: Selection): RangeBounds[] => [...(sel.extra ?? []), boundsOf(sel)];
/** Ctrl+click: keep what is selected and start another range, given as a selection of its own. */
export const addRange = (sel: Selection, next: Selection): Selection => ({ ...next, extra: allBounds(sel) });
export const inAny = (sel: Selection, r: number, c: number): boolean => allBounds(sel).some((b) => inRange(b, r, c));

/** What is left of `b` when `cut` is taken out: up to four rectangles. */
const without = (b: RangeBounds, cut: RangeBounds): RangeBounds[] => {
  if (cut.r1 < b.r0 || cut.r0 > b.r1 || cut.c1 < b.c0 || cut.c0 > b.c1) return [b];
  const out: RangeBounds[] = [];
  if (cut.r0 > b.r0) out.push({ ...b, r1: cut.r0 - 1 });
  if (cut.r1 < b.r1) out.push({ ...b, r0: cut.r1 + 1 });
  const r0 = Math.max(b.r0, cut.r0);
  const r1 = Math.min(b.r1, cut.r1);
  if (cut.c0 > b.c0) out.push({ r0, r1, c0: b.c0, c1: cut.c0 - 1 });
  if (cut.c1 < b.c1) out.push({ r0, r1, c0: cut.c1 + 1, c1: b.c1 });
  return out;
};

/** True when every cell of `area` is selected. */
export const covers = (sel: Selection, area: RangeBounds): boolean =>
  allBounds(sel).reduce<RangeBounds[]>((left, b) => left.flatMap((x) => without(x, b)), [area]).length === 0;

/**
 * Ctrl+click (or Ctrl+drag) on selected cells: take `cut` out of the selection, like Ctrl+click on a selected
 * item in a file list. Null when nothing would be left (the selection stays as it was).
 */
export function deselect(sel: Selection, cut: RangeBounds): Selection | null {
  const rest = allBounds(sel).flatMap((b) => without(b, cut));
  if (rest.length === 0) return null;
  // the range holding the cursor goes last, so the cursor stays inside the "current" range
  const at = rest.findIndex((b) => inRange(b, sel.active.r, sel.active.c));
  const cur = rest.splice(at >= 0 ? at : rest.length - 1, 1)[0]!;
  const active = at >= 0 ? sel.active : { r: cur.r0, c: cur.c0 };
  return { active, anchor: { r: cur.r0, c: cur.c0 }, focus: { r: cur.r1, c: cur.c1 }, ...(rest.length ? { extra: rest } : {}) };
}

export type FillDir = "down" | "up" | "right" | "left";
export interface FillPlan {
  dir: FillDir;
  source: RangeBounds;
  target: RangeBounds;
}

/** A drag from the fill handle: the new cells run from the range toward `hover`, along the longer way. */
export function fillTarget(src: RangeBounds, hover: Pos): FillPlan | null {
  const dr = hover.r > src.r1 ? hover.r - src.r1 : hover.r < src.r0 ? hover.r - src.r0 : 0;
  const dc = hover.c > src.c1 ? hover.c - src.c1 : hover.c < src.c0 ? hover.c - src.c0 : 0;
  if (dr === 0 && dc === 0) return null;
  if (Math.abs(dr) >= Math.abs(dc)) {
    return dr > 0
      ? { dir: "down", source: src, target: { r0: src.r1 + 1, r1: hover.r, c0: src.c0, c1: src.c1 } }
      : { dir: "up", source: src, target: { r0: hover.r, r1: src.r0 - 1, c0: src.c0, c1: src.c1 } };
  }
  return dc > 0
    ? { dir: "right", source: src, target: { c0: src.c1 + 1, c1: hover.c, r0: src.r0, r1: src.r1 } }
    : { dir: "left", source: src, target: { c0: hover.c, c1: src.c0 - 1, r0: src.r0, r1: src.r1 } };
}

/**
 * Ctrl+D / Ctrl+R: the first row (column) of the selection fills the rest; with a single row (column)
 * selected, the neighbour above (left) is copied into it.
 */
export function fillByKey(b: RangeBounds, dir: "down" | "right"): FillPlan | null {
  if (dir === "down") {
    if (b.r1 > b.r0) return { dir, source: { ...b, r1: b.r0 }, target: { ...b, r0: b.r0 + 1 } };
    if (b.r0 > 0) return { dir, source: { ...b, r0: b.r0 - 1, r1: b.r0 - 1 }, target: b };
    return null;
  }
  if (b.c1 > b.c0) return { dir, source: { ...b, c1: b.c0 }, target: { ...b, c0: b.c0 + 1 } };
  if (b.c0 > 0) return { dir, source: { ...b, c0: b.c0 - 1, c1: b.c0 - 1 }, target: b };
  return null;
}
