// Interaction shared by every chart: hover/tap highlight, one tooltip, selection, keyboard walking, legend highlight.
// Marks are plain SVG shapes carrying `data-mk` (identity), optional `data-s` (series) and `data-tip` (what the
// tooltip says). One set of handlers on the figure does the rest by event delegation, and highlight classes are
// toggled on the DOM directly, so moving the pointer never re-renders the chart (large charts stay fast).
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";

export interface TipRow { c?: string; k?: string; v: string }
export interface Tip { h?: string; rows?: TipRow[]; f?: string }

/** The props that make a shape interactive. `s` is its series (legend highlight); `tip` is what it says. */
export function mark(id: string, tip: Tip, s?: number): { className: string; "data-mk": string; "data-s"?: number; "data-tip": string } {
  return { className: "chart-mark", "data-mk": id, ...(s === undefined ? {} : { "data-s": s }), "data-tip": JSON.stringify(tip) };
}

function parse(raw: string | null | undefined): Tip | null {
  if (!raw) return null;
  try { return JSON.parse(raw) as Tip; } catch { return null; }
}

const esc = (id: string): string => id.replace(/["\\]/g, "\\$&");

interface Shown { tip: Tip; key: string }

export interface Interaction {
  figureProps: {
    ref: (el: HTMLElement | null) => void | (() => void);
    tabIndex: number;
    onPointerMove: (e: PointerEvent) => void;
    onPointerDown: (e: PointerEvent) => void;
    onPointerLeave: (e: PointerEvent) => void;
    onClick: (e: React.MouseEvent) => void;
    onKeyDown: (e: KeyboardEvent) => void;
    onBlur: () => void;
  };
  shown: Shown | null;
  tipRef: React.RefObject<HTMLDivElement | null>;
  selected: string | null;
  clear: () => void;
  /** Highlight every mark of a series (or one mark by id) while a legend entry is hovered. */
  legendFocus: (target: { s?: number; id?: string } | null) => void;
  select: (id: string) => void;
}

export function useChartInteraction(): Interaction {
  const fig = useRef<HTMLElement | null>(null);
  const tipRef = useRef<HTMLDivElement | null>(null);
  const cur = useRef<Element[]>([]);
  const curKey = useRef<string>("");
  const wasFocused = useRef(false);
  const touch = useRef(false);
  const last = useRef({ x: 0, y: 0 });
  const [shown, setShown] = useState<Shown | null>(null);
  const [selected, setSelected] = useState<string | null>(null);

  const unfocus = useCallback(() => {
    for (const el of cur.current) el.classList.remove("is-focus");
    cur.current = [];
    curKey.current = "";
    fig.current?.classList.remove("has-focus", "has-series-focus");
  }, []);

  // `series`: the highlight comes from a legend entry (every mark of that series), not from one mark
  const focusEls = useCallback((els: Element[], key: string, series = false) => {
    for (const el of cur.current) el.classList.remove("is-focus");
    cur.current = els;
    curKey.current = key;
    for (const el of els) el.classList.add("is-focus");
    fig.current?.classList.toggle("has-focus", els.length > 0 && !series);
    fig.current?.classList.toggle("has-series-focus", els.length > 0 && series);
  }, []);

  const place = useCallback((x: number, y: number) => {
    last.current = { x, y };
    const f = fig.current;
    const tip = tipRef.current;
    if (!f || !tip) return;
    const box = f.getBoundingClientRect();
    const w = tip.offsetWidth;
    const h = tip.offsetHeight;
    let px = x - box.left + 14;
    let py = y - box.top + 14;
    if (px + w > box.width) px = x - box.left - w - 14; // flip to the other side of the pointer
    if (px < 0) px = Math.max(0, Math.min(box.width - w, x - box.left - w / 2));
    if (py + h > box.height + 40) py = y - box.top - h - 14; // flip above
    py = Math.max(0, py);
    tip.style.transform = `translate(${Math.round(px)}px, ${Math.round(py)}px)`;
  }, []);

  const show = useCallback((el: Element, x: number, y: number) => {
    const id = el.getAttribute("data-mk") ?? "";
    if (id !== curKey.current) {
      const t = parse(el.getAttribute("data-tip"));
      focusEls([el], id);
      setShown(t ? { tip: t, key: id } : null);
    }
    place(x, y);
  }, [focusEls, place]);

  const hide = useCallback(() => { unfocus(); setShown(null); }, [unfocus]);

  const markAt = (target: EventTarget | null): Element | null =>
    target instanceof Element && fig.current?.contains(target) ? target.closest("[data-mk]") : null;

  // the tooltip is positioned after React has drawn its new content (its size is only known then)
  useLayoutEffect(() => {
    if (shown) place(last.current.x, last.current.y);
  }, [shown, place]);

  // selection: a ring on the chosen mark that stays when the pointer leaves
  useEffect(() => {
    const root = fig.current;
    if (!root) return;
    root.querySelectorAll(".is-selected").forEach((e) => e.classList.remove("is-selected"));
    if (selected) root.querySelector(`[data-mk="${esc(selected)}"]`)?.classList.add("is-selected");
  });

  // The SVG is drawn on a 360-unit canvas and scaled to the space it has. Text is sized the other way round, so it
  // stays about 11px on a phone and on a full page alike (a big chart gets more room, not bigger letters).
  const attach = useCallback((el: HTMLElement | null) => {
    fig.current = el;
    if (!el || typeof ResizeObserver === "undefined") return undefined;
    const ro = new ResizeObserver(([e]) => {
      const w = e?.contentRect.width ?? 0;
      if (w > 0) el.style.setProperty("--chart-fs", `${Math.min(13, Math.max(4, (12.5 * 360) / w)).toFixed(2)}px`);
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const toggle = (id: string) => setSelected((s) => (s === id ? null : id));

  const walk = (dir: 1 | -1) => {
    const all = [...(fig.current?.querySelectorAll("[data-mk]") ?? [])];
    if (all.length === 0) return;
    const at = all.findIndex((e) => e.getAttribute("data-mk") === curKey.current);
    const next = all[(at < 0 ? (dir === 1 ? 0 : all.length - 1) : (at + dir + all.length) % all.length)]!;
    const r = next.getBoundingClientRect();
    show(next, r.left + r.width / 2, r.top);
  };

  return {
    figureProps: {
      ref: attach,
      tabIndex: 0,
      onPointerMove: (e) => {
        const el = markAt(e.target);
        if (el) show(el, e.clientX, e.clientY);
        else if (e.pointerType === "mouse" && curKey.current) hide();
      },
      onPointerDown: (e) => {
        const el = markAt(e.target);
        touch.current = e.pointerType === "touch";
        wasFocused.current = el !== null && el.getAttribute("data-mk") === curKey.current;
        if (el) show(el, e.clientX, e.clientY); // a tap shows the tooltip: touch never needs hover
        else hide();
      },
      onPointerLeave: (e) => { if (e.pointerType === "mouse") hide(); },
      onClick: (e) => {
        const el = markAt(e.target);
        if (!el) return;
        const id = el.getAttribute("data-mk") ?? "";
        // mouse: a click selects; touch: the first tap shows, a second tap on the same mark selects
        if (!touch.current || wasFocused.current) toggle(id);
      },
      onKeyDown: (e) => {
        if (e.key === "ArrowRight" || e.key === "ArrowDown") { e.preventDefault(); walk(1); }
        else if (e.key === "ArrowLeft" || e.key === "ArrowUp") { e.preventDefault(); walk(-1); }
        else if ((e.key === "Enter" || e.key === " ") && curKey.current) { e.preventDefault(); toggle(curKey.current); }
        else if (e.key === "Escape") { hide(); setSelected(null); }
      },
      onBlur: () => { if (cur.current.length) hide(); },
    },
    shown,
    tipRef,
    selected,
    clear: () => setSelected(null),
    select: (id) => toggle(id),
    legendFocus: (target) => {
      if (!target) { unfocus(); return; }
      const root = fig.current;
      if (!root) return;
      const q = target.id !== undefined ? `[data-mk="${esc(target.id)}"]` : `[data-s="${target.s}"]`;
      focusEls([...root.querySelectorAll(q)], target.id ?? `s${target.s}`, target.id === undefined);
    },
  };
}

/** The shared tooltip surface. It sits inside the figure and is moved with a transform (no re-render per pixel). */
export function ChartTooltip({ shown, tipRef }: { shown: Shown | null; tipRef: React.RefObject<HTMLDivElement | null> }): ReactNode {
  const t = shown?.tip;
  return (
    <div ref={tipRef} className={`chart-tip${t ? " is-on" : ""}`} role="status" aria-live="polite">
      {t ? (
        <div dir="auto">
          {t.h ? <div className="chart-tip-head"><bdi>{t.h}</bdi></div> : null}
          {(t.rows ?? []).map((r, i) => (
            <div className="chart-tip-row" key={i}>
              <span className="chart-tip-key">{r.c ? <i style={{ background: r.c }} /> : null}{r.k ? <bdi>{r.k}</bdi> : null}</span>
              <span className="chart-tip-val"><bdi>{r.v}</bdi></span>
            </div>
          ))}
          {t.f ? <div className="chart-tip-foot"><bdi>{t.f}</bdi></div> : null}
        </div>
      ) : null}
    </div>
  );
}
