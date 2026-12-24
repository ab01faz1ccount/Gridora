// Virtualized grid. DOM-based (apps/DESIGN.md 3.3): correct bidi/RTL text, IME and accessibility come
// from the browser. Only the visible window (+ overscan) is rendered; cells arrive in blocks from
// the BlockCache. The sheet's own direction (`rtl`) decides column order and arrow-key meaning,
// independent of the UI language.
import { Icon } from "@/components/Icon";
import {
  memo,
  useCallback,
  useEffect,
  useLayoutEffect,
  useId,
  useMemo,
  useImperativeHandle,
  useRef,
  useState,
  useSyncExternalStore,
  type ClipboardEvent as ReactClipboardEvent,
  type CSSProperties,
  type KeyboardEvent as ReactKeyboardEvent,
  type MouseEvent as ReactMouseEvent,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
  type Ref,
} from "react";
import type { FormulaAssist } from "./assist";
import { useT } from "@/i18n";
import { formatNumber } from "@/i18n/format";
import { usePrefs } from "@/state/prefs";
import { BlockCache } from "./block-cache";
import { cellDisplay, type DisplayPrefs } from "./cellText";
import { styleCss, type StyleStore } from "./styles";
import type { DataSource } from "./datasource";
import {
  columnLetters,
  makeScroller,
  heightAxis,
  variableAxis,
  visibleRange,
  type Axis,
} from "./geometry";
import {
  addRange, allBounds, boundsOf, covers, deselect, fillByKey, fillTarget, inAny, navigate, single, type FillPlan, type Pos, type RangeBounds, type Selection } from "./selection";
import { cellRaw } from "./summary";
import { pasteEdits, toTsv } from "./clipboard";
import type { CellEdit } from "@contracts";

export const ROW_H = 26;
const EDIT_LINE_H = 18;
const MIN_ROW_PX = 8;
const MAX_ROW_PX = 545; // 409 points
export const COL_W = 110;
export const HEADER_H = 28;
export const HEADER_W = 64;
export const MIN_COL_W = 40;
export const MAX_COL_W = 600;
const ROW_OVERSCAN = 8;
const COL_OVERSCAN = 2;

/** What a parent can ask of the grid (Find moves the cursor to a match). */
export interface GridHandle {
  goTo(r: number, c: number): void;
  /** Puts the keyboard focus back on the grid (after a toolbar button). */
  focus(): void;
  /** Copy / cut the selection to the clipboard, like Ctrl+C / Ctrl+X; false when it could not be done (the grid has said why, or the browser refused). */
  copy(): Promise<boolean>;
  cut(): Promise<boolean>;
  /** Paste text (tab/newline separated) at the selection, as Ctrl+V would. */
  paste(text: string, force?: boolean): void;
}

/** What was asked for a menu on the grid: where (cell, whole column, whole row, the corner) and at which screen point. */
export type ContextKind = "cell" | "col" | "row" | "corner";
export interface GridContext {
  kind: ContextKind;
  r: number;
  c: number;
  x: number;
  y: number;
}

/** Header-filter arrows: drawn in row `row` over columns c0..c1; `active` columns are filtered. */
export interface FilterButtons {
  row: number;
  c0: number;
  c1: number;
  active: ReadonlySet<number>;
}

export interface GridProps {
  handleRef?: Ref<GridHandle>;
  /** A right-click, Shift+F10 / the menu key, or a long touch: the page opens its menu for that place. */
  onContextRequest?: (ctx: GridContext) => void;
  /** Rows a filter hides, as inclusive runs [first, last]. They take no room and the cursor skips them. */
  hidden?: ReadonlyArray<readonly [number, number]>;
  filter?: FilterButtons;
  onFilterOpen?: (c: number, anchor: DOMRect) => void;
  /** Cells with a pick-from-list rule show an arrow when active; it asks for the list next to `anchor`. */
  hasPicker?: (r: number, c: number) => boolean;
  onPickerOpen?: (r: number, c: number, anchor: DOMRect) => void;
  /** Things drawn over the cells (text boxes); `place` turns a cell into a position in the visible layer, or null when it is not drawn. */
  renderOverlay?: (place: (r: number, c: number) => { top: number; start: number } | null, locate: (r: number, c: number) => { top: number; start: number }) => ReactNode;
  /** What the editor opens with, given the cell's own text (a price cell opens with its link). */
  editText?: (r: number, c: number, raw: string) => string;
  /** Text drawn before a cell's own text (the tick of a tick-box cell). */
  cellMark?: (r: number, c: number, text: string) => string; // a tick box drawn before the text; clicking it toggles the cell
  /** Space on the active cell: toggles it when it is a tick-box cell (true = handled). */
  onToggleCell?: (r: number, c: number) => boolean;
  /** Ctrl+D / Ctrl+R or a drag of the fill handle: continue `source` into the adjacent `target`. */
  onFill?: (plan: FillPlan) => void;
  /** Rows and columns kept in view while scrolling (off in the very tall "scaled" mode). */
  frozen?: { rows: number; cols: number };
  source: DataSource;
  rtl: boolean;
  /** Test/measurement hooks. */
  cache?: BlockCache;
  viewport?: { width: number; height: number };
  colWidth?: (c: number) => number;
  onSelectionChange?: (sel: Selection) => void;
  label?: string;
  /** Editing is on when this is given: the text a person typed into a cell (empty = clear). */
  onEdit?: (r: number, c: number, text: string) => void;
  /** One text into every selected cell (also ranges picked apart with Ctrl+click), as one step */
  onEditMany?: (cells: Pos[], text: string) => void;
  /** Suggests function names and argument names while a formula is typed (optional) */
  assist?: FormulaAssist;
  onClear?: (b: RangeBounds | RangeBounds[]) => void;
  onUndo?: () => void;
  onRedo?: () => void;
  /** Pasted cells, as one change. The grid has already selected the pasted range. */
  onPaste?: (edits: CellEdit[]) => void;
  /** Copy/cut/paste could not be done: not all cells are loaded, or too many cells. */
  onClipboardProblem?: (reason: "notLoaded" | "tooLarge") => void;
  /** Cells were copied (or cut): where they were and the text that went to the clipboard. */
  onCopied?: (b: RangeBounds, text: string) => void;
  /** Text is about to be pasted; return true when the page handled it (it asks what to paste first). */
  onPasteText?: (text: string, sel: RangeBounds) => boolean;
  /** Looks of the cells' format ids (font, colours ...); without it cells are drawn plain. */
  styles?: StyleStore;
  /** Merged ranges (0-based, both ends included): the top-left cell is drawn over the whole range, the others not at all. */
  merges?: readonly { r0: number; c0: number; r1: number; c1: number }[];
  /** Custom row heights in pixels (row index -> height); rows without one have the default height. */
  rowHeights?: Readonly<Record<number, number>>;
  /** A row border was dragged (rows get `px`) or double-clicked (px null: the default again). */
  onRowHeight?: (rows: number[], px: number | null) => void;
  /** Colours the colour rules give to a cell; they win over the cell's own format. */
  condLook?: (r: number, c: number) => CSSProperties | undefined;
  /** The rows and columns in view (with overscan), told again whenever they change. */
  onViewport?: (v: { r0: number; r1: number; c0: number; c1: number }) => void;
  /** Ctrl+B / Ctrl+I / Ctrl+U. */
  onFormatKey?: (k: "bold" | "italic" | "underline" | "strike") => void;
}

function withCondLook(own: CSSProperties | undefined, cond: CSSProperties | undefined): CSSProperties | undefined {
  return cond ? { ...own, ...cond } : own;
}

const noSubscribe = (): (() => void) => () => undefined;
const zero = (): number => 0;

interface Editing {
  r: number;
  c: number;
  original: string; // what the cell held when editing began; an unchanged commit sends nothing
}

interface CellEditorProps {
  top: number;
  start: number;
  w: number;
  h?: number;
  initial: string;
  label: string;
  onKeyDown: (e: ReactKeyboardEvent<HTMLTextAreaElement>, draft: string) => void;
  onBlur: (draft: string) => void;
  assist?: FormulaAssist;
  /** the box covers a merged range */
  merged?: boolean;
  /** the cell's own font, colours and alignment, so the text does not move when editing starts */
  look?: CSSProperties;
  /** more than one cell is selected: offer to write the text into all of them */
  fill?: { label: string; run: (draft: string) => void };
}

/** Writing into more cells at once than this is a job for the fill handle or an operation, not the keyboard. */
const MAX_FILL_CELLS = 5000;

/** The text box over the active cell. It owns the draft, so typing does not re-render the grid. */
function CellEditor(p: CellEditorProps) {
  const [draft, setDraft] = useState(p.initial);
  const [pos, setPos] = useState(p.initial.length); // where the caret is (drives the suggestions)
  const [pick, setPick] = useState(0);
  const [closed, setClosed] = useState(false); // Escape closes the suggestions first, and a second one cancels the edit
  const listId = useId();
  const ref = useRef<HTMLTextAreaElement>(null);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.focus({ preventScroll: true });
    el.setSelectionRange(el.value.length, el.value.length);
  }, []);
  const caret = useRef<number | null>(null); // where the caret goes after an inserted new line (applied once the text is rendered)
  useLayoutEffect(() => {
    if (caret.current === null) return;
    ref.current?.setSelectionRange(caret.current, caret.current);
    caret.current = null;
  }, [draft]);
  // long text wraps inside the box: measure it and make the box tall enough
  const [wrapped, setWrapped] = useState(0);
  useLayoutEffect(() => {
    const el = ref.current;
    if (el && el.scrollHeight > el.clientHeight) setWrapped(el.scrollHeight + 4);
  }, [draft, ref]);
  const assist = p.assist;
  const options = useMemo(() => (assist && !closed ? assist.suggest(draft, pos) : []), [assist, closed, draft, pos]);
  const hint = useMemo(() => (assist && options.length === 0 ? assist.hint(draft, pos) : null), [assist, options.length, draft, pos]);
  const at = Math.min(pick, Math.max(0, options.length - 1));
  const accept = (id: string) => {
    if (!assist) return;
    const done = assist.complete(draft, pos, id);
    caret.current = done.caret;
    setPos(done.caret);
    setPick(0);
    setDraft(done.text);
  };
  return (
    // The box is positioned in the grid's own direction. The input inside has dir="auto" (its text may be Latin
    // or Persian), and a logical offset on the input itself would flip with that and land on the wrong side.
    <div className="gv-editor-box" style={{ top: p.top, insetInlineStart: p.start, inlineSize: p.w, blockSize: Math.max(p.h ?? ROW_H, wrapped, draft.split("\n").length * EDIT_LINE_H + 8) }}>
      <textarea ref={ref} className={"gv-editor" + (p.merged ? " gv-editor-merged" : "")} style={p.look} dir="auto" value={draft} aria-label={p.label} rows={1} spellCheck={false}
        role={options.length ? "combobox" : undefined} aria-expanded={options.length ? true : undefined} aria-controls={options.length ? listId : undefined}
        aria-activedescendant={options.length ? `${listId}-${at}` : undefined} aria-autocomplete={assist ? "list" : undefined}
        onChange={(e) => { setDraft(e.target.value); setPos(e.target.selectionStart); setClosed(false); setPick(0); }}
        onSelect={(e) => setPos(e.currentTarget.selectionStart)}
        onKeyDown={(e) => {
          e.stopPropagation(); // arrows, Home/End and letters belong to the text box, not the grid
          const el = e.currentTarget;
          if (options.length && !e.nativeEvent.isComposing) {
            const go = (k: number) => { e.preventDefault(); setPick((at + k + options.length) % options.length); };
            if (e.key === "ArrowDown") return go(1);
            if (e.key === "ArrowUp") return go(-1);
            const chosen = options[at];
            if ((e.key === "Enter" || e.key === "Tab") && chosen && !e.altKey) { e.preventDefault(); return accept(chosen.id); }
            if (e.key === "Escape") { e.preventDefault(); return setClosed(true); }
          }
          // a new line inside the cell: Alt+Enter (as in Excel) or the down arrow when the caret is on the last line
          // (the down arrow does nothing while editing otherwise; after editing it still moves to the cell below)
          const lastLine = !el.value.slice(el.selectionEnd).includes("\n");
          if (!e.nativeEvent.isComposing && ((e.key === "Enter" && e.altKey) || (e.key === "ArrowDown" && !e.shiftKey && !e.altKey && lastLine))) {
            e.preventDefault();
            const a = el.selectionStart, b = el.selectionEnd;
            const next = `${draft.slice(0, a)}\n${draft.slice(b)}`;
            caret.current = a + 1;
            setDraft(next);
            return;
          }
          if (p.fill && e.key === "Enter" && (e.ctrlKey || e.metaKey) && !draft.startsWith("=")) {
            e.preventDefault();
            p.fill.run(draft);
            return;
          }
          p.onKeyDown(e, draft);
        }}
        onBlur={() => p.onBlur(draft)} />
      {p.fill && !draft.startsWith("=") ? (
        <button type="button" className="gv-fill-all" tabIndex={-1} onPointerDown={(e) => e.preventDefault()}
          onMouseDown={(e) => e.preventDefault()} onClick={() => p.fill?.run(draft)}>{p.fill.label}</button>
      ) : null}
      {options.length ? (
        <ul id={listId} role="listbox" className="gv-assist" aria-label={p.label}>
          {options.map((o, i) => (
            <li key={o.id} id={`${listId}-${i}`} role="option" aria-selected={i === at} className={"gv-assist-item" + (i === at ? " gv-assist-on" : "")}
              onMouseDown={(e) => { e.preventDefault(); accept(o.id); }}>
              <bdi dir="ltr" className="gv-assist-id">{o.id}</bdi>
              {o.name ? <span className="gv-assist-name">{o.name}</span> : null}
              {i === at && o.summary ? <span className="gv-assist-sum">{o.summary}</span> : null}
            </li>
          ))}
        </ul>
      ) : hint ? (
        <div className="gv-assist gv-assist-hint" role="status"><bdi dir="ltr">{hint.before}<b>{hint.active}</b>{hint.after}</bdi></div>
      ) : null}
    </div>
  );
}

interface CellViewProps {
  /** Height of a merged cell (the rows it covers); one row when absent. */
  h?: number;
  merged?: boolean;
  id: string;
  r: number;
  c: number;
  top: number;
  start: number;
  w: number;
  text: string;
  mark?: string;
  kind: string;
  loading: boolean;
  failed: boolean;
  selected: boolean;
  active: boolean;
  look?: CSSProperties;
}

const CellView = memo(function CellView(p: CellViewProps) {
  const cls =
    "gv-cell" +
    (p.merged ? " gv-merged" : "") +
    ` gv-${p.kind}` +
    (p.loading ? " gv-loading" : "") +
    (p.failed ? " gv-failed" : "") +
    (p.selected ? " gv-selected" : "") +
    (p.active ? " gv-active" : "");
  return (
    <div id={p.id} role="gridcell" aria-colindex={p.c + 1} aria-selected={p.selected || undefined}
      aria-busy={p.loading || undefined} className={cls}
      style={{ ...p.look, top: p.top, insetInlineStart: p.start, inlineSize: p.w, blockSize: p.h ?? ROW_H }}
      data-r={p.r} data-c={p.c}>
      {p.mark ? <span className="gv-check" data-check="" aria-hidden="true">{p.mark}</span> : null}
      {p.kind === "str" ? <bdi>{p.text}</bdi> : p.kind === "err" ? <bdi dir="ltr">{p.text}</bdi> : p.text}
    </div>
  );
});

export function Grid({
  source, rtl, onEditMany, cache: cacheProp, viewport, hidden, filter, onFilterOpen, hasPicker, onPickerOpen, renderOverlay, editText, cellMark, onToggleCell, colWidth, onSelectionChange, label,
  onEdit, assist, onClear, onUndo, onRedo, onPaste, onClipboardProblem, onCopied, onPasteText, handleRef, onFill, frozen, styles, onFormatKey, condLook, onViewport, merges, rowHeights, onRowHeight, onContextRequest,
}: GridProps) {
  const t = useT();
  const prefs = usePrefs();
  const scrollerRef = useRef<HTMLDivElement>(null);
  const bodyLayerRef = useRef<HTMLDivElement>(null);
  const rowHdrLayerRef = useRef<HTMLDivElement>(null);
  const leftLayerRef = useRef<HTMLDivElement>(null);

  // data
  const cache = useMemo(() => cacheProp ?? new BlockCache(source), [cacheProp, source]);
  useEffect(() => () => (cacheProp ? undefined : cache.dispose()), [cache, cacheProp]);
  useSyncExternalStore(cache.subscribe, cache.getVersion);
  useSyncExternalStore(styles?.subscribe ?? noSubscribe, styles?.getVersion ?? zero);

  // geometry
  // a row border being dragged shows its new height at once; it is saved when the pointer is released
  const [dragH, setDragH] = useState<Record<number, number>>({});
  const heights = useMemo(() => ({ ...rowHeights, ...dragH }), [rowHeights, dragH]);
  const rows = useMemo(
    () => heightAxis(source.rowCount, ROW_H, hidden ?? [], heights), [source.rowCount, hidden, heights],
  );
  // widths changed by dragging a column border (kept while the sheet is open, not saved)
  const [widths, setWidths] = useState<Record<number, number>>({});
  const cols: Axis = useMemo(
    () => variableAxis(source.colCount, (c) => widths[c] ?? colWidth?.(c) ?? COL_W),
    [source.colCount, colWidth, widths],
  );

  // viewport size (px of the scroller), scroll position
  const [size, setSize] = useState(viewport ?? { width: 800, height: 500 });
  const [scroll, setScroll] = useState({ top: 0, left: 0 });
  useLayoutEffect(() => {
    if (viewport) return;
    const el = scrollerRef.current;
    if (!el) return;
    const measure = () => setSize({ width: el.clientWidth, height: el.clientHeight });
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [viewport]);

  const bodyH = Math.max(0, size.height - HEADER_H);
  const bodyW = Math.max(0, size.width - HEADER_W);
  const scroller = useMemo(() => makeScroller(rows.total, bodyH), [rows.total, bodyH]);
  // frozen panes need real (unscaled) scrolling; a sheet tall enough to be scaled is shown unfrozen
  const fr = scroller.scaled ? 0 : Math.min(frozen?.rows ?? 0, Math.max(0, source.rowCount - 1));
  const fc = scroller.scaled ? 0 : Math.min(frozen?.cols ?? 0, Math.max(0, source.colCount - 1));
  const frozenH = rows.offset(fr);
  const frozenW = cols.offset(fc);
  const contentTop = scroller.toContent(scroll.top);
  const contentLeft = Math.abs(scroll.left); // RTL scrollLeft is <= 0

  const rr = visibleRange(rows, contentTop, bodyH, ROW_OVERSCAN);
  const cr = visibleRange(cols, contentLeft, bodyW, COL_OVERSCAN);

  // ask the cache for what is on screen (+ one block of prefetch in each direction)
  useEffect(() => {
    if (rr.last < rr.first || cr.last < cr.first) return;
    if (fr > 0) cache.ensure(0, fr - 1, Math.max(cr.first, 0), cr.last);
    if (fc > 0) cache.ensure(rr.first - 100, rr.last + 100, 0, fc - 1);
    if (fr > 0 && fc > 0) cache.ensure(0, fr - 1, 0, fc - 1);
    cache.ensure(rr.first - 100, rr.last + 100, cr.first, cr.last);
  }, [cache, rr.first, rr.last, cr.first, cr.last, fr, fc]);

  useEffect(() => {
    if (rr.last >= rr.first && cr.last >= cr.first) onViewport?.({ r0: rr.first, r1: rr.last, c0: cr.first, c1: cr.last });
  }, [onViewport, rr.first, rr.last, cr.first, cr.last]);

  // position the layers: in scaled mode this changes on EVERY scroll event; it is one style write
  const layerTop = scroll.top + rows.offset(rr.first) - contentTop;
  useLayoutEffect(() => {
    const px = `${layerTop}px`;
    if (bodyLayerRef.current) bodyLayerRef.current.style.top = px;
    if (rowHdrLayerRef.current) rowHdrLayerRef.current.style.top = px;
    if (leftLayerRef.current) leftLayerRef.current.style.top = px;
  });

  const onScroll = useCallback(() => {
    const el = scrollerRef.current;
    if (el) setScroll({ top: el.scrollTop, left: el.scrollLeft });
  }, []);

  // selection
  const [sel, setSel] = useState<Selection>(single({ r: 0, c: 0 }));
  const bounds = boundsOf(sel);
  const ranges = allBounds(sel);
  const update = useCallback(
    (s: Selection) => {
      setSel(s);
      onSelectionChange?.(s);
    },
    [onSelectionChange],
  );

  const dims = { rowCount: source.rowCount, colCount: source.colCount, rtl,
    lastRow: source.usedRows === undefined ? undefined : Math.max(0, source.usedRows - 1),
    lastCol: source.usedCols === undefined ? undefined : Math.max(0, source.usedCols - 1),
    pageRows: Math.max(1, Math.floor(bodyH / ROW_H) - 1) };

  /** A move that lands on a hidden row goes on to the nearest shown one in the same direction (else stays). */
  const skipHidden = (next: Selection | null, from: Selection): Selection | null => {
    if (!next || !hidden?.length) return next;
    const fix = (p: Pos, prev: Pos): Pos => {
      if (!rows.isHidden(p.r)) return p;
      const dir = p.r >= prev.r ? 1 : -1;
      const r = rows.shown(p.r, dir);
      return { r: r >= 0 ? r : rows.shown(prev.r, dir === 1 ? -1 : 1), c: p.c };
    };
    const moved = { active: fix(next.active, from.active), anchor: fix(next.anchor, from.anchor), focus: fix(next.focus, from.focus) };
    return moved.active.r < 0 || moved.anchor.r < 0 || moved.focus.r < 0 ? null : moved;
  };

  const mergeAt = (r: number, c: number) => merges?.find((m) => r >= m.r0 && r <= m.r1 && c >= m.c0 && c <= m.c1);
  /** A merged range is one cell: a move inside it goes on past its edge, a move into it lands on its first cell. */
  const skipMerged = (next: Selection | null, from: Selection): Selection | null => {
    if (!next || next.anchor !== next.focus) return next; // extending a range keeps its own corners
    let p = next.active;
    const own = mergeAt(from.active.r, from.active.c);
    if (own && mergeAt(p.r, p.c) === own) {
      const dr = Math.sign(p.r - from.active.r), dc = Math.sign(p.c - from.active.c);
      const out = { r: dr > 0 ? own.r1 + 1 : dr < 0 ? own.r0 - 1 : from.active.r, c: dc > 0 ? own.c1 + 1 : dc < 0 ? own.c0 - 1 : from.active.c };
      p = out.r >= 0 && out.r < source.rowCount && out.c >= 0 && out.c < source.colCount ? out : { r: own.r0, c: own.c0 };
    }
    const into = mergeAt(p.r, p.c);
    if (into) p = { r: into.r0, c: into.c0 };
    return p === next.active ? next : single(p);
  };

  const scrollIntoView = useCallback(
    (p: Pos) => {
      const el = scrollerRef.current;
      if (!el) return;
      // vertical (through the scroll mapping)
      const rowTop = rows.offset(p.r);
      const rowBottom = rowTop + rows.size(p.r);
      const curTop = scroller.toContent(el.scrollTop);
      if (p.r >= fr) {
        if (rowTop < curTop + frozenH) el.scrollTop = scroller.toScroll(rowTop - frozenH);
        else if (rowBottom > curTop + bodyH) el.scrollTop = scroller.toScroll(rowBottom - bodyH);
      }
      // horizontal
      const colStart = cols.offset(p.c);
      const colEnd = colStart + cols.size(p.c);
      const curLeft = Math.abs(el.scrollLeft);
      const sign = rtl ? -1 : 1;
      if (p.c >= fc) {
        if (colStart < curLeft + frozenW) el.scrollLeft = sign * (colStart - frozenW);
        else if (colEnd > curLeft + bodyW) el.scrollLeft = sign * (colEnd - bodyW);
      }
    },
    [rows, cols, scroller, bodyH, bodyW, rtl, fr, fc, frozenH, frozenW],
  );


  // fill handle: drag the square at the corner of the selection over the cells to fill
  const [fillPlan, setFillPlan] = useState<FillPlan | null>(null);
  /** Ctrl+drag that takes cells out of the selection: what was selected before and where it began */
  const cutRef = useRef<{ base: Selection; from: Pos } | null>(null);
  const fillRef = useRef<{ source: RangeBounds; plan: FillPlan | null } | null>(null);
  const startFill = (e: ReactPointerEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    fillRef.current = { source: bounds, plan: null };
    const stop = () => {
      window.removeEventListener("pointerup", stop);
      window.removeEventListener("pointercancel", stop);
      const cur = fillRef.current;
      fillRef.current = null;
      setFillPlan(null);
      if (cur?.plan) {
        const { source: s, target: tg } = cur.plan;
        update({ active: { r: s.r0, c: s.c0 }, anchor: { r: Math.min(s.r0, tg.r0), c: Math.min(s.c0, tg.c0) },
          focus: { r: Math.max(s.r1, tg.r1), c: Math.max(s.c1, tg.c1) } });
        onFill?.(cur.plan);
      }
    };
    window.addEventListener("pointerup", stop);
    window.addEventListener("pointercancel", stop);
  };

  // editing
  const [editing, setEditing] = useState<Editing | null>(null);
  const editingRef = useRef<Editing | null>(null);
  const [initial, setInitial] = useState(""); // text the editor opens with
  const editable = Boolean(onEdit);

  const startEdit = (at: Pos, typed?: string) => {
    if (!onEdit) return;
    const merged = mergeAt(at.r, at.c);
    const p = merged ? { r: merged.r0, c: merged.c0 } : at; // typing into a merged cell goes to the cell that is shown
    const look = cache.getCell(p.r, p.c);
    // Keep the typed text if there is one; otherwise show the cell as it is, which needs it loaded.
    if (typed === undefined && look.status !== "loaded") return;
    const original = editText ? editText(p.r, p.c, cellRaw(look.cell)) : cellRaw(look.cell);
    scrollIntoView(p);
    const next = { r: p.r, c: p.c, original };
    editingRef.current = next; // the ref is what handlers read; the state only drives rendering
    setEditing(next);
    setInitial(typed ?? original);
  };

  /** Ends editing. `move` is the key that ended it (Enter/Tab move the cursor like a spreadsheet). */
  const finishEdit = (draft: string, commit: boolean, move?: { key: string; shift: boolean }) => {
    const cur = editingRef.current;
    if (!cur) return;
    editingRef.current = null; // a blur that follows must not commit twice
    setEditing(null);
    if (commit && draft !== cur.original) onEdit?.(cur.r, cur.c, draft);
    if (move) {
      const from = single({ r: cur.r, c: cur.c });
      const next = skipMerged(skipHidden(navigate(from, { key: move.key, shift: move.shift }, dims), from), from);
      if (next) {
        update(next);
        scrollIntoView(next.focus);
      }
      scrollerRef.current?.focus({ preventScroll: true });
    } else if (!commit) {
      scrollerRef.current?.focus({ preventScroll: true });
    }
  };

  /** Every selected cell a person can see (hidden rows and cells covered by a merge are left alone). */
  const selectedCells = (): Pos[] => {
    const found = new Map<string, Pos>();
    for (const b of ranges) {
      if ((b.r1 - b.r0 + 1) * (b.c1 - b.c0 + 1) > MAX_FILL_CELLS) return [];
      for (let r = b.r0; r <= b.r1; r++) {
        if (hidden?.length && rows.isHidden(r)) continue;
        for (let c = b.c0; c <= b.c1; c++) {
          const m = mergeAt(r, c);
          if (!m || (m.r0 === r && m.c0 === c)) found.set(`${r}:${c}`, { r, c });
        }
        if (found.size > MAX_FILL_CELLS) return [];
      }
    }
    return [...found.values()];
  };
  const fillAll = () => {
    if (!onEditMany) return undefined;
    const cells = selectedCells();
    if (cells.length < 2) return undefined;
    return {
      label: t("grid.fillAll", { n: formatNumber(cells.length, prefs.digits, 0) }),
      run: (draft: string) => {
        editingRef.current = null; // the blur that follows must not write the first cell again
        setEditing(null);
        onEditMany(cells, draft);
        scrollerRef.current?.focus({ preventScroll: true });
      },
    };
  };

  const onEditorKey = (e: ReactKeyboardEvent<HTMLTextAreaElement>, draft: string) => {
    if (e.nativeEvent.isComposing) return; // an IME candidate is being confirmed, not a command
    if (e.key === "Enter" || e.key === "Tab") {
      e.preventDefault();
      finishEdit(draft, true, { key: e.key, shift: e.shiftKey });
    } else if (e.key === "Escape") {
      e.preventDefault();
      finishEdit(draft, false);
    }
  };

  const onKeyDown = (e: ReactKeyboardEvent<HTMLDivElement>) => {
    if (onContextRequest && !editing && ((e.shiftKey && e.key === "F10") || e.key === "ContextMenu")) {
      e.preventDefault();
      askContextFromKeyboard();
      return;
    }
    const mod = e.ctrlKey || e.metaKey;
    if (mod && (e.code === "KeyZ" || e.code === "KeyY")) {
      // by physical key, so it also works on a Persian keyboard layout
      const redo = e.code === "KeyY" || e.shiftKey;
      const fn = redo ? onRedo : onUndo;
      if (fn) {
        e.preventDefault();
        fn();
      }
      return;
    }
    if (mod && (e.code === "KeyD" || e.code === "KeyR") && editable && onFill) {
      e.preventDefault();
      const plan = fillByKey(bounds, e.code === "KeyD" ? "down" : "right");
      if (plan) onFill(plan);
      return;
    }
    if (mod && !e.shiftKey && !e.altKey && onFormatKey && editable) {
      const k = e.code === "KeyB" ? "bold" : e.code === "KeyI" ? "italic" : e.code === "KeyU" ? "underline" : e.code === "Digit5" ? "strike" : null;
      if (k) {
        e.preventDefault();
        onFormatKey(k);
        return;
      }
    }
    if (editable) {
      if (e.key === " " && !mod && !e.altKey && !e.shiftKey && onToggleCell?.(sel.active.r, sel.active.c)) {
        e.preventDefault();
        return;
      }
      if (e.key === "Enter" && !mod && !e.altKey && !e.shiftKey) {
        // Enter on a tick box ticks it, on a pick-from-list cell it opens the list; anywhere else it moves down
        const { r, c } = sel.active;
        if (onToggleCell?.(r, c)) {
          e.preventDefault();
          return;
        }
        if (onPickerOpen && hasPicker?.(r, c)) {
          e.preventDefault();
          openPicker(r, c);
          return;
        }
      }
      if (e.key === "F2") {
        e.preventDefault();
        startEdit(sel.active);
        return;
      }
      if (e.key === "Delete" || e.key === "Backspace") {
        e.preventDefault();
        onClear?.(ranges);
        return;
      }
      if (e.key.length === 1 && !mod && !e.altKey) {
        e.preventDefault();
        startEdit(sel.active, e.key); // typing replaces the content, like a spreadsheet
        return;
      }
    }
    const next = skipMerged(skipHidden(navigate(sel, { key: e.key, shift: e.shiftKey, ctrl: e.ctrlKey || e.metaKey }, dims), sel), sel);
    if (!next) return;
    e.preventDefault();
    update(next);
    scrollIntoView(next.focus);
  };

  /** The list opens next to the cell itself. */
  const openPicker = (r: number, c: number) => {
    const cell = document.getElementById(`gv-${r}-${c}`);
    if (cell) onPickerOpen?.(r, c, cell.getBoundingClientRect());
  };

  // clipboard: events fire on the focused grid; while the cell editor is open they belong to its text box
  const inEditor = (e: ReactClipboardEvent<HTMLDivElement>) => e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement;
  const copySelection = (e: ReactClipboardEvent<HTMLDivElement>): boolean => {
    const res = toTsv(cache, bounds, hidden?.length ? rows.isHidden : undefined);
    if (!res.ok) {
      e.preventDefault();
      onClipboardProblem?.(res.reason);
      return false;
    }
    e.clipboardData.setData("text/plain", res.text);
    e.preventDefault();
    onCopied?.(bounds, res.text);
    return true;
  };
  const onCopy = (e: ReactClipboardEvent<HTMLDivElement>) => {
    if (inEditor(e)) return;
    copySelection(e);
  };
  const onCut = (e: ReactClipboardEvent<HTMLDivElement>) => {
    if (inEditor(e) || !editable) return;
    // Cut copies and clears at once (undo brings the cells back); nothing is cleared if the copy failed
    if (copySelection(e)) onClear?.(bounds);
  };
  const pasteText = useCallback((text: string, force = false) => {
    if (!onPaste) return;
    if (!force && onPasteText?.(text, boundsOf(sel))) return;
    const res = pasteEdits(text, boundsOf(sel), (r, c) => ({
      calendar: prefs.calendar,
      asText: styles?.get(cache.getCell(r, c).cell?.s)?.number_format === "@", // a Text cell keeps what is pasted as text
    }));
    if (!res.ok) {
      if (res.reason === "tooLarge") onClipboardProblem?.("tooLarge");
      return;
    }
    const r = res.range;
    update({ active: { r: r.r0, c: r.c0 }, anchor: { r: r.r0, c: r.c0 }, focus: { r: r.r1, c: r.c1 } });
    onPaste(res.edits);
  }, [onPaste, onPasteText, sel, prefs.calendar, styles, cache, update, onClipboardProblem]);
  // from a menu there is no copy event on the grid, so the text goes to the clipboard directly
  const copyToClipboard = useCallback(async (): Promise<boolean> => {
    const res = toTsv(cache, boundsOf(sel), hidden?.length ? rows.isHidden : undefined);
    if (!res.ok) {
      onClipboardProblem?.(res.reason);
      return false;
    }
    try {
      await navigator.clipboard.writeText(res.text);
      onCopied?.(boundsOf(sel), res.text);
      return true;
    } catch {
      return false;
    }
  }, [cache, sel, hidden, rows, onClipboardProblem, onCopied]);
  useImperativeHandle(handleRef, () => ({
    focus: () => scrollerRef.current?.focus({ preventScroll: true }),
    copy: copyToClipboard,
    cut: () => copyToClipboard().then((ok) => { if (ok && editable) onClear?.(boundsOf(sel)); return ok; }),
    paste: pasteText,
    goTo: (r: number, c: number) => {
      const p = { r: Math.min(Math.max(0, r), Math.max(0, source.rowCount - 1)), c: Math.min(Math.max(0, c), Math.max(0, source.colCount - 1)) };
      update(single(p));
      scrollIntoView(p);
    },
  }), [source.rowCount, source.colCount, update, scrollIntoView, pasteText, copyToClipboard, editable, onClear, sel]);
  const onPasteEvent = (e: ReactClipboardEvent<HTMLDivElement>) => {
    if (inEditor(e) || !onPaste) return;
    e.preventDefault();
    pasteText(e.clipboardData.getData("text/plain"));
  };

  // pointer selection: cells carry their own coordinates (data-r / data-c)
  const startResize = (c: number, e: ReactPointerEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    const startX = e.clientX;
    const startW = cols.size(c);
    const sign = rtl ? -1 : 1;
    const move = (ev: PointerEvent) => {
      const w = Math.min(MAX_COL_W, Math.max(MIN_COL_W, Math.round(startW + sign * (ev.clientX - startX))));
      setWidths((prev) => (prev[c] === w ? prev : { ...prev, [c]: w }));
    };
    const stop = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", stop);
      window.removeEventListener("pointercancel", stop);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", stop);
    window.addEventListener("pointercancel", stop);
  };
  /** The rows a border drag applies to: the selected rows when this row is among them, else just this row. */
  const rowsFor = (r: number): number[] => {
    const hit = ranges.find((b) => r >= b.r0 && r <= b.r1 && b.c0 <= 0 && b.c1 >= source.colCount - 1);
    const lo = hit ? hit.r0 : r;
    const hi = hit ? Math.min(hit.r1, lo + 4999) : r;
    return Array.from({ length: hi - lo + 1 }, (_v, i) => lo + i);
  };
  const startRowResize = (r: number, e: ReactPointerEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    const startY = e.clientY;
    const startH = rows.size(r);
    let last = startH;
    const move = (ev: PointerEvent) => {
      last = Math.min(MAX_ROW_PX, Math.max(MIN_ROW_PX, Math.round(startH + ev.clientY - startY)));
      setDragH({ [r]: last });
    };
    const stop = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", stop);
      window.removeEventListener("pointercancel", stop);
      setDragH({});
      if (last !== startH) onRowHeight?.(rowsFor(r), last);
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", stop);
    window.addEventListener("pointercancel", stop);
  };
  const resetRowHeight = (r: number) => onRowHeight?.(rowsFor(r), null);
  const resetWidth = (c: number) =>
    setWidths((prev) => {
      const next = { ...prev };
      delete next[c];
      return next;
    });

  // ---- menus: right-click, the menu key / Shift+F10, and a long touch all ask the page for a menu at a place ----
  const longPressed = useRef(false); // a long touch opened the menu: the browser's own contextmenu event that follows is ignored
  const longPress = useRef<{ timer: number; x: number; y: number } | null>(null);
  const wholeColumn = (c: number) => inAny(sel, 0, c) && inAny(sel, Math.max(0, source.rowCount - 1), c);
  const wholeRow = (r: number) => inAny(sel, r, 0) && inAny(sel, r, Math.max(0, source.colCount - 1));
  const askContext = (el: HTMLElement, x: number, y: number): boolean => {
    if (!onContextRequest) return false;
    const hdr = el.closest<HTMLElement>("[data-hdr-c],[data-hdr-r]");
    if (hdr) {
      const isCol = hdr.dataset.hdrC !== undefined;
      const idx = Number(isCol ? hdr.dataset.hdrC : hdr.dataset.hdrR);
      if (!(isCol ? wholeColumn(idx) : wholeRow(idx))) update(headerSelection(hdr, null));
      onContextRequest(isCol ? { kind: "col", r: 0, c: idx, x, y } : { kind: "row", r: idx, c: 0, x, y });
      return true;
    }
    if (el.closest(".gv-corner")) {
      onContextRequest({ kind: "corner", r: 0, c: 0, x, y });
      return true;
    }
    const cell = el.closest<HTMLElement>("[data-r]");
    if (!cell) return false;
    const p = { r: Number(cell.dataset.r), c: Number(cell.dataset.c) };
    if (!inAny(sel, p.r, p.c)) update(single(p));
    onContextRequest({ kind: "cell", ...p, x, y });
    return true;
  };
  const onContextMenu = (e: ReactMouseEvent<HTMLDivElement>) => {
    const el = e.target as HTMLElement;
    if (!onContextRequest || el.closest("textarea,input,[data-textbox]")) return; // typing and text boxes keep their own menus
    e.preventDefault();
    if (longPressed.current) { longPressed.current = false; return; }
    askContext(el, e.clientX, e.clientY);
  };
  const clearLongPress = () => {
    if (longPress.current) window.clearTimeout(longPress.current.timer);
    longPress.current = null;
  };
  const startLongPress = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (e.pointerType !== "touch" || !onContextRequest) return;
    clearLongPress();
    longPressed.current = false;
    const el = e.target as HTMLElement;
    const x = e.clientX, y = e.clientY;
    longPress.current = { x, y, timer: window.setTimeout(() => { longPress.current = null; longPressed.current = askContext(el, x, y); }, 550) };
  };
  const moveLongPress = (e: ReactPointerEvent<HTMLDivElement>) => {
    const lp = longPress.current;
    if (lp && Math.hypot(e.clientX - lp.x, e.clientY - lp.y) > 10) clearLongPress();
  };
  const askContextFromKeyboard = () => {
    if (!onContextRequest) return;
    const host = scrollerRef.current;
    const cellEl = document.getElementById(`gv-${sel.active.r}-${sel.active.c}`);
    const box = (cellEl ?? host)?.getBoundingClientRect();
    if (!box) return;
    const kind: ContextKind = wholeColumn(sel.active.c) && sel.anchor.r !== sel.focus.r ? "col"
      : wholeRow(sel.active.r) && sel.anchor.c !== sel.focus.c ? "row" : "cell";
    onContextRequest({ kind, r: sel.active.r, c: sel.active.c, x: box.left + Math.min(24, box.width / 2), y: box.bottom - 4 });
  };

  const onClick = (e: ReactMouseEvent<HTMLDivElement>) => {
    const box = (e.target as HTMLElement).closest("[data-check]");
    const cell = box?.closest<HTMLElement>("[data-r]");
    if (cell && editable && !e.ctrlKey && !e.metaKey && !e.shiftKey) onToggleCell?.(Number(cell.dataset.r), Number(cell.dataset.c));
  };
  const onDoubleClick = (e: ReactMouseEvent<HTMLDivElement>) => {
    if ((e.target as HTMLElement).closest("[data-check]")) return;
    const target = (e.target as HTMLElement).closest<HTMLElement>("[data-r]");
    if (target) startEdit({ r: Number(target.dataset.r), c: Number(target.dataset.c) });
  };
  const onPointerDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    if ((e.target as HTMLElement).closest("[data-fill-handle]")) return;
    cutRef.current = null;
    longPressed.current = false; // a new press: a browser that sent no contextmenu event after the last long touch must not swallow this one
    if (e.button === 2) return; // the menu's own business: do not move the selection before it has looked at it
    startLongPress(e);
    // a click on a column or row header selects the whole column or row (Shift extends)
    const hdr = (e.target as HTMLElement).closest<HTMLElement>("[data-hdr-c],[data-hdr-r]");
    if (hdr) {
      scrollerRef.current?.focus({ preventScroll: true });
      if (e.ctrlKey || e.metaKey) {
        const whole = headerSelection(hdr, null);
        const b = boundsOf(whole);
        // Ctrl on a column or row that is already selected takes it out; otherwise it is added, kept apart
        update((covers(sel, b) ? deselect(sel, b) : null) ?? addRange(sel, whole));
      }
      else update(headerSelection(hdr, e.shiftKey ? sel : null));
      return;
    }
    const target = (e.target as HTMLElement).closest<HTMLElement>("[data-r]");
    if (!target) return;
    const p = { r: Number(target.dataset.r), c: Number(target.dataset.c) };
    scrollerRef.current?.focus({ preventScroll: true });
    if (e.ctrlKey || e.metaKey) {
      if (inAny(sel, p.r, p.c)) {
        // Ctrl on a selected cell takes it out (dragging on takes the whole rectangle out)
        cutRef.current = { base: sel, from: p };
        const rest = deselect(sel, { r0: p.r, r1: p.r, c0: p.c, c1: p.c });
        if (rest) update(rest);
      } else update(addRange(sel, single(p)));
    } else if (e.shiftKey) update({ ...sel, focus: p });
    else update(single(p));
  };
  /** Selection for a click on a header: the whole column or row; with `from`, extended from its anchor. */
  const headerSelection = (hdr: HTMLElement, from: Selection | null): Selection => {
    const lastR = Math.max(0, source.rowCount - 1);
    const lastC = Math.max(0, source.colCount - 1);
    if (hdr.dataset.hdrC !== undefined) {
      const c = Number(hdr.dataset.hdrC);
      if (from) return { ...from, focus: { r: lastR, c } };
      return { active: { r: 0, c }, anchor: { r: 0, c }, focus: { r: lastR, c } };
    }
    const r = Number(hdr.dataset.hdrR);
    if (from) return { ...from, focus: { r, c: lastC } };
    return { active: { r, c: 0 }, anchor: { r, c: 0 }, focus: { r, c: lastC } };
  };
  const onPointerOver = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (e.buttons !== 1) return; // dragging with the primary button extends the range
    const hdr = (e.target as HTMLElement).closest<HTMLElement>("[data-hdr-c],[data-hdr-r]");
    if (hdr && !fillRef.current) {
      const wholeCols = sel.anchor.r === 0 && sel.focus.r === Math.max(0, source.rowCount - 1);
      const wholeRows = sel.anchor.c === 0 && sel.focus.c === Math.max(0, source.colCount - 1);
      if ((hdr.dataset.hdrC !== undefined && wholeCols) || (hdr.dataset.hdrR !== undefined && wholeRows)) {
        update(headerSelection(hdr, sel));
      }
      return;
    }
    const target = (e.target as HTMLElement).closest<HTMLElement>("[data-r]");
    if (!target) return;
    if (cutRef.current && (e.ctrlKey || e.metaKey)) {
      const { base, from } = cutRef.current;
      const to = { r: Number(target.dataset.r), c: Number(target.dataset.c) };
      const cut = { r0: Math.min(from.r, to.r), r1: Math.max(from.r, to.r), c0: Math.min(from.c, to.c), c1: Math.max(from.c, to.c) };
      update(deselect(base, cut) ?? base);
      return;
    }
    if (fillRef.current) {
      const plan = fillTarget(fillRef.current.source, { r: Number(target.dataset.r), c: Number(target.dataset.c) });
      fillRef.current.plan = plan;
      setFillPlan(plan);
      return;
    }
    update({ ...sel, focus: { r: Number(target.dataset.r), c: Number(target.dataset.c) } });
  };

  const display: DisplayPrefs = {
    digits: prefs.digits, calendar: prefs.calendar, locale: prefs.locale,
    trueText: t("grid.true"), falseText: t("grid.false"),
  };

  // build the visible cells
  const inView = (merges ?? []).filter((m) => m.r1 >= rr.first && m.r0 <= rr.last && m.c1 >= cr.first && m.c0 <= cr.last);
  const cellAt = (r: number, c: number, top: number, start: number) => {
    const merge = inView.find((m) => r >= m.r0 && r <= m.r1 && c >= m.c0 && c <= m.c1);
    if (merge && (r !== merge.r0 || c !== merge.c0)) return null; // covered by the merge drawn at its top-left cell
    const look = cache.getCell(r, c);
    const d = cellDisplay(look.cell, display);
    styles?.need(look.cell?.s);
    return (
      <CellView key={c} merged={Boolean(merge)} id={`gv-${r}-${c}`} r={r} c={c} top={top} start={start}
        w={merge ? cols.offset(merge.c1 + 1) - cols.offset(merge.c0) : cols.size(c)}
        h={merge ? rows.offset(merge.r1 + 1) - rows.offset(merge.r0) : heights[r] !== undefined ? rows.size(r) : undefined}
        text={d.text} mark={cellMark?.(r, c, d.text).trim() || undefined} kind={d.kind}
        loading={look.status === "loading" || look.status === "absent"} failed={look.status === "error"}
        selected={inAny(sel, r, c)} active={sel.active.r === r && sel.active.c === c}
        look={withCondLook(styleCss(styles?.get(look.cell?.s)), condLook?.(r, c))} />
    );
  };
  const cells = [];
  const rowHeaders = [];
  const leftCells = []; // frozen columns, scrolling rows
  for (let r = rr.first; r <= rr.last; r++) {
    if (rows.isHidden(r)) continue;
    const top = rows.offset(r) - rows.offset(rr.first);
    if (r >= fr) {
      rowHeaders.push(
        <div key={r} className={"gv-rowhdr-cell" + (ranges.some((b) => r >= b.r0 && r <= b.r1) ? " gv-hdr-selected" : "")}
          style={{ top, blockSize: rows.size(r) }} data-hdr-r={r} aria-hidden="true">
          {r + 1}
          {onRowHeight ? <div className="gv-rowgrip" onPointerDown={(e) => startRowResize(r, e)} onDoubleClick={() => resetRowHeight(r)} /> : null}
        </div>,
      );
    }
    const rowCells = [];
    const leftRow = [];
    for (let c = Math.max(cr.first, 0); c <= cr.last; c++) {
      if (r < fr) continue; // frozen rows are drawn in their own band
      if (c >= fc) rowCells.push(cellAt(r, c, top, cols.offset(c) - cols.offset(cr.first)));
    }
    for (let c = 0; c < fc && r >= fr; c++) leftRow.push(cellAt(r, c, top, cols.offset(c)));
    cells.push(
      <div key={r} role="row" aria-rowindex={r + 2} style={{ display: "contents" }}>
        {rowCells}
      </div>,
    );
    if (leftRow.length) leftCells.push(<div key={r} role="presentation" style={{ display: "contents" }}>{leftRow}</div>);
  }
  // frozen rows (a sticky band under the column headers) and the corner where both meet
  const topHeaders = [];
  const topCells = [];
  const cornerCells = [];
  for (let r = 0; r < fr; r++) {
    if (rows.isHidden(r)) continue;
    topHeaders.push(
      <div key={r} className={"gv-rowhdr-cell" + (ranges.some((b) => r >= b.r0 && r <= b.r1) ? " gv-hdr-selected" : "")}
        style={{ top: rows.offset(r), blockSize: rows.size(r) }} data-hdr-r={r} aria-hidden="true">{r + 1}</div>,
    );
    const row = [];
    for (let c = Math.max(cr.first, fc); c <= cr.last; c++) row.push(cellAt(r, c, rows.offset(r), cols.offset(c) - cols.offset(Math.max(cr.first, fc))));
    topCells.push(<div key={r} role="row" aria-rowindex={r + 2} style={{ display: "contents" }}>{row}</div>);
    for (let c = 0; c < fc; c++) cornerCells.push(cellAt(r, c, rows.offset(r), cols.offset(c)));
  }
  // filter arrows sit in the header row of the filtered range, over its columns
  const filterButtons = (left: (c: number) => number, top: number, from: number, to: number) => {
    if (!filter || !onFilterOpen) return null;
    const out = [];
    for (let c = Math.max(filter.c0, from); c <= Math.min(filter.c1, to); c++) {
      const on = filter.active.has(c);
      out.push(
        <button key={c} type="button" className={"gv-filter-btn" + (on ? " gv-filter-on" : "")} tabIndex={-1}
          aria-label={t("filter.button", { name: columnLetters(c) })} aria-pressed={on}
          style={{ top: top + 3, insetInlineStart: left(c) + cols.size(c) - 20 }}
          onPointerDown={(e) => e.stopPropagation()}
          onClick={(e) => onFilterOpen(c, e.currentTarget.getBoundingClientRect())}>
          <Icon name="chevronDown" />
        </button>,
      );
    }
    return out;
  };
  const colHeaders = [];
  for (let c = cr.first; c <= cr.last; c++) {
    colHeaders.push(
      <div key={c} className={"gv-colhdr-cell" + (ranges.some((b) => c >= b.c0 && c <= b.c1) ? " gv-hdr-selected" : "")}
        style={{ insetInlineStart: cols.offset(c) - cols.offset(cr.first), inlineSize: cols.size(c), blockSize: HEADER_H }}
        role="columnheader" data-hdr-c={c} aria-colindex={c + 1} aria-label={t("grid.colHeader", { name: columnLetters(c) })}>
        <bdi dir="ltr">{columnLetters(c)}</bdi>
        <div className="gv-grip" role="separator" aria-orientation="vertical" aria-label={t("grid.resizeColumn", { name: columnLetters(c) })}
          data-grip={c} onPointerDown={(e) => startResize(c, e)} onDoubleClick={() => resetWidth(c)} />
      </div>,
    );
  }

  const editorAt = (top: number, start: number) => {
    if (!editing) return null;
    // the box covers exactly what is drawn: the whole range for a merged cell, with the cell's own look
    const m = mergeAt(editing.r, editing.c);
    const style = cache.getCell(editing.r, editing.c).cell?.s;
    const look = withCondLook(styleCss(styles?.get(style)), condLook?.(editing.r, editing.c));
    return (
      <CellEditor key={`${editing.r}:${editing.c}`} initial={initial} label={t("grid.cellEditor")} top={top} start={start}
        w={m ? cols.offset(m.c1 + 1) - cols.offset(m.c0) : cols.size(editing.c)}
        h={m ? rows.offset(m.r1 + 1) - rows.offset(m.r0) : rows.size(editing.r)} merged={Boolean(m)}
        look={{ ...look, textAlign: look?.textAlign ?? (rtl ? "right" : "left") }}
        onKeyDown={onEditorKey} onBlur={(draft) => finishEdit(draft, true)} assist={assist} fill={fillAll()} />
    );
  };
  const inFrozenCorner = editing && editing.r < fr && editing.c < fc;
  const inFrozenTop = editing && editing.r < fr && editing.c >= fc && editing.c >= cr.first && editing.c <= cr.last;
  const inFrozenLeft = editing && editing.c < fc && editing.r >= fr && editing.r >= rr.first && editing.r <= rr.last;

  const activeId = `gv-${sel.active.r}-${sel.active.c}`;
  const activeRendered = sel.active.r >= rr.first && sel.active.r <= rr.last &&
    sel.active.c >= cr.first && sel.active.c <= cr.last;

  return (
    <div ref={scrollerRef} className="gv-scroller" dir={rtl ? "rtl" : "ltr"} role="grid" tabIndex={0}
      aria-label={label ?? t("grid.label")} aria-rowcount={source.rowCount + 1} aria-colcount={source.colCount}
      aria-activedescendant={activeRendered ? activeId : undefined} aria-multiselectable="true"
      onScroll={onScroll} onKeyDown={onKeyDown} onClick={onClick} onDoubleClick={onDoubleClick}
      onCopy={onCopy} onCut={onCut} onPaste={onPasteEvent} onPointerDown={onPointerDown} onPointerOver={onPointerOver} onContextMenu={onContextMenu}
      onPointerUp={clearLongPress} onPointerCancel={clearLongPress} onPointerMove={moveLongPress}
      data-rows={source.rowCount} data-scaled={scroller.scaled || undefined}>
      <div className="gv-content" style={{ inlineSize: HEADER_W + cols.total, blockSize: HEADER_H + scroller.proxyPx }}>
        <div className="gv-top" style={{ blockSize: HEADER_H }}>
          <div className="gv-corner" style={{ inlineSize: HEADER_W, blockSize: HEADER_H }} />
          <div className="gv-colhdr" style={{ inlineSize: cols.total, blockSize: HEADER_H }}>
            <div className="gv-layer" style={{ insetInlineStart: cols.offset(cr.first) }} role="row" aria-rowindex={1}>
              {colHeaders}
            </div>
          </div>
        </div>
        {fr > 0 ? (
          <div className="gv-frozen-top" style={{ blockSize: frozenH, marginBlockEnd: -frozenH, inlineSize: HEADER_W + cols.total, insetBlockStart: HEADER_H }}>
            <div className="gv-frozen-hdr" style={{ inlineSize: HEADER_W, blockSize: frozenH }}>{topHeaders}</div>
            {fc > 0 ? (
              <div className="gv-frozen-corner" style={{ inlineSize: frozenW, blockSize: frozenH, insetInlineStart: HEADER_W }}>
                {cornerCells}{inFrozenCorner && editing ? editorAt(rows.offset(editing.r), cols.offset(editing.c)) : null}
              </div>
            ) : null}
            <div className="gv-frozen-run" style={{ inlineSize: cols.total - frozenW, blockSize: frozenH }}>
              <div className="gv-layer" style={{ insetInlineStart: cols.offset(Math.max(cr.first, fc)) - frozenW }}>{topCells}
                {filter && filter.row < fr ? filterButtons((c) => cols.offset(c) - cols.offset(Math.max(cr.first, fc)), rows.offset(filter.row),
                  Math.max(cr.first, fc), cr.last) : null}
                {inFrozenTop && editing ? editorAt(rows.offset(editing.r), cols.offset(editing.c) - cols.offset(Math.max(cr.first, fc))) : null}
              </div>
            </div>
          </div>
        ) : null}
        <div className="gv-main" style={{ blockSize: scroller.proxyPx }}>
          <div className="gv-rowhdr" style={{ inlineSize: HEADER_W, blockSize: scroller.proxyPx }}>
            <div ref={rowHdrLayerRef} className="gv-layer">{rowHeaders}</div>
          </div>
          {fc > 0 ? (
            <div className="gv-frozen-left" style={{ inlineSize: frozenW, blockSize: scroller.proxyPx, marginInlineEnd: -frozenW, insetInlineStart: HEADER_W }}>
              <div ref={leftLayerRef} className="gv-layer" style={{ inlineSize: frozenW }}>{leftCells}
                {inFrozenLeft && editing ? editorAt(rows.offset(editing.r) - rows.offset(rr.first), cols.offset(editing.c)) : null}
              </div>
            </div>
          ) : null}
          <div className="gv-body" style={{ inlineSize: cols.total, blockSize: scroller.proxyPx }}>
            <div ref={bodyLayerRef} className="gv-layer" style={{ insetInlineStart: cols.offset(cr.first) }}>
              {cells}
              {filter && filter.row >= Math.max(rr.first, fr) && filter.row <= rr.last && !rows.isHidden(filter.row)
                ? filterButtons((c) => cols.offset(c) - cols.offset(cr.first), rows.offset(filter.row) - rows.offset(rr.first),
                  Math.max(cr.first, fc), cr.last) : null}
              {renderOverlay?.((r, c) => r >= rr.first && r <= rr.last && c >= cr.first && c <= cr.last
                ? { top: rows.offset(r) - rows.offset(rr.first), start: cols.offset(c) - cols.offset(cr.first) } : null,
                (r, c) => ({ top: rows.offset(r) - rows.offset(rr.first), start: cols.offset(c) - cols.offset(cr.first) }))}
              {onPickerOpen && hasPicker?.(sel.active.r, sel.active.c) && !editing && !rows.isHidden(sel.active.r)
                && sel.active.r >= Math.max(rr.first, fr) && sel.active.r <= rr.last && sel.active.c >= Math.max(cr.first, fc) && sel.active.c <= cr.last ? (
                <button type="button" className="gv-filter-btn gv-pick-btn" tabIndex={-1} aria-label={t("validation.pick")}
                  style={{ top: rows.offset(sel.active.r) - rows.offset(rr.first) + 3,
                    insetInlineStart: cols.offset(sel.active.c) - cols.offset(cr.first) + cols.size(sel.active.c) - 20 }}
                  onPointerDown={(e) => e.stopPropagation()}
                  onClick={() => openPicker(sel.active.r, sel.active.c)}><Icon name="chevronDown" /></button>
              ) : null}
              {onFill && !editing && bounds.r1 >= rr.first && bounds.r1 <= rr.last && bounds.c1 >= cr.first && bounds.c1 <= cr.last ? (
                <div className="gv-fill-handle" data-fill-handle="" aria-hidden="true" onPointerDown={startFill}
                  style={{ top: rows.offset(bounds.r1) - rows.offset(rr.first) + rows.size(bounds.r1) - 5,
                    insetInlineStart: cols.offset(bounds.c1) - cols.offset(cr.first) + cols.size(bounds.c1) - 5 }} />
              ) : null}
              {fillPlan ? (
                <div className="gv-fill-preview" aria-hidden="true"
                  style={{ top: rows.offset(fillPlan.target.r0) - rows.offset(rr.first),
                    insetInlineStart: cols.offset(fillPlan.target.c0) - cols.offset(cr.first),
                    blockSize: rows.offset(fillPlan.target.r1 + 1) - rows.offset(fillPlan.target.r0),
                    inlineSize: cols.offset(fillPlan.target.c1 + 1) - cols.offset(fillPlan.target.c0) }} />
              ) : null}
              {editing && editing.r >= Math.max(rr.first, fr) && editing.r <= rr.last && editing.c >= Math.max(cr.first, fc) && editing.c <= cr.last
                ? editorAt(rows.offset(editing.r) - rows.offset(rr.first), cols.offset(editing.c) - cols.offset(cr.first)) : null}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
