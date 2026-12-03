// Draws the plain `ChartData` the server computes as SVG (bar, line, area, scatter, pie).
// No chart library: the data is small and the output must follow the page's colours, digits and direction.
// All arithmetic lives in chartLayout.ts; this file only turns it into shapes, labels and notes.
import type { ChartData, ChartNote, ChartSpec } from "@contracts";
import { useId, type ReactElement } from "react";
import { formatNumber } from "@/i18n/format";
import { useT, type MessageKey } from "@/i18n";
import { usePrefs, type Digits } from "@/state/prefs";
import {
  asBoxes, asHeatmap, asHistogram, asTreemap, asWaterfall, signed, waterfallExtent, buildSegments, compact, heatFill, inset, squarify, linePieces, localizeDigits, niceTicks, pickLabelIndexes, pieSlices, shorten, stackMode,
  ticksWithin, valueRange, type Seg,
} from "./chartLayout";

const W = 360;
const COLORS = ["var(--accent)", "#c2410c", "#15803d", "#7e22ce", "#0e7490", "#a16207"];
const color = (k: number): string => COLORS[k % COLORS.length]!;

export function ChartView({ spec, data }: { spec: ChartSpec; data: ChartData }) {
  const digits = usePrefs((s) => s.digits);
  const label = spec.title ?? spec.type;
  const empty = data.categories.length === 0 || data.series.length === 0;
  const body = spec.type === "waterfall" ? <Waterfall spec={spec} data={data} label={label} digits={digits} />
    : spec.type === "heatmap" ? <Heatmap spec={spec} data={data} label={label} digits={digits} />
    : spec.type === "treemap" ? <Treemap spec={spec} data={data} label={label} digits={digits} />
    : spec.type === "histogram" ? <Histogram spec={spec} data={data} label={label} digits={digits} />
    : spec.type === "boxplot" ? <BoxPlot spec={spec} data={data} label={label} digits={digits} />
    : empty ? null : spec.type === "pie" ? <Pie spec={spec} data={data} label={label} digits={digits} />
    : spec.type === "scatter" ? <Scatter spec={spec} data={data} label={label} digits={digits} />
    : <Cartesian spec={spec} data={data} label={label} digits={digits} />;
  return (
    <figure className="chart">
      {body}
      {!empty && spec.type !== "pie" && spec.options.legend && data.series.length > 1 ? (
        <figcaption className="chart-legend">
          {data.series.map((s, k) => <span key={k}><i style={{ background: color(k) }} /><bdi>{s.name}</bdi></span>)}
        </figcaption>
      ) : null}
      <Notes notes={data.notes ?? []} />
    </figure>
  );
}

interface Props { spec: ChartSpec; data: ChartData; label: string; digits: Digits }

const num = (v: number, digits: Digits): string => formatNumber(v, digits, 2);

function AxisTitle({ text, x, y, rotate }: { text?: string; x: number; y: number; rotate?: boolean }) {
  if (!text) return null;
  return <text x={x} y={y} textAnchor="middle" className="chart-text chart-axis-title" transform={rotate ? `rotate(-90 ${x} ${y})` : undefined}>{text}</text>;
}

const STEP_COLOR = { increase: "#15803d", decrease: "#b91c1c", zero: "#6b7280", total: "var(--accent)", final: "var(--accent)" } as const;

function Waterfall({ spec, data, label, digits }: Props) {
  const t = useT();
  const meta = asWaterfall(data.meta);
  if (!meta || meta.steps.length === 0) return null;
  const steps = meta.steps;
  const titles = spec.options.axis_titles ?? {};
  const H = 220;
  const pad = { l: 44 + (titles.y ? 14 : 0), r: 12, t: 16, b: 32 + (titles.x ? 14 : 0) };
  const plotW = W - pad.l - pad.r;
  const plotH = H - pad.t - pad.b;
  const { lo, hi } = waterfallExtent(steps);
  const ya = niceTicks(lo, hi);
  const py = (y: number) => pad.t + (1 - (y - ya.lo) / (ya.hi - ya.lo || 1)) * plotH;
  const band = plotW / steps.length;
  const bw = Math.min(40, band * 0.7);
  const cx = (i: number) => pad.l + (i + 0.5) * band;
  const name = (st: (typeof steps)[number]) => (st.type === "final" ? t("charts.waterfall.total") : st.name);
  const fmt = (n: number) => num(n, digits);
  const labels = spec.options.labels === "value" && steps.length <= 14;
  const names = pickLabelIndexes(steps.length, Math.max(1, Math.floor(plotW / 46)));
  const present = new Set(steps.map((st) => (st.type === "final" ? "total" : st.type)));
  return (
    <>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label} style={{ direction: "ltr" }} className="chart-svg">
        {ya.ticks.map((tk) => (
          <g key={`y${tk}`}>
            <line x1={pad.l} x2={W - pad.r} y1={py(tk)} y2={py(tk)} className="chart-grid" />
            <text x={pad.l - 4} y={py(tk) + 3} textAnchor="end" className="chart-text">{localizeDigits(compact(tk), digits)}</text>
          </g>
        ))}
        {ya.lo < 0 && ya.hi > 0 ? <line x1={pad.l} x2={W - pad.r} y1={py(0)} y2={py(0)} className="chart-axis" /> : null}
        {steps.slice(0, -1).map((st, i) => (
          <line key={`k${i}`} x1={cx(i) + bw / 2} x2={cx(i + 1) - bw / 2} y1={py(st.end)} y2={py(st.end)} stroke="currentColor" strokeOpacity={0.5} strokeDasharray="2 2" />
        ))}
        {steps.map((st, i) => {
          const top = py(Math.max(st.start, st.end));
          const h = Math.max(1.5, Math.abs(py(st.start) - py(st.end)));
          const isTotal = st.type === "total" || st.type === "final";
          const text = isTotal ? fmt(st.end) : `${signed(st.delta, fmt)} → ${fmt(st.end)}`;
          return (
            <g key={i}>
              <rect x={cx(i) - bw / 2} y={top} width={bw} height={h} fill={STEP_COLOR[st.type]}><title>{`${name(st)}: ${text}`}</title></rect>
              {labels ? (
                <text x={cx(i)} y={st.delta < 0 && !isTotal ? top + h + 10 : top - 3} textAnchor="middle" className="chart-text chart-value">
                  {isTotal ? localizeDigits(compact(st.end), digits) : localizeDigits(signed(st.delta, compact), digits)}
                </text>
              ) : null}
            </g>
          );
        })}
        {names.map((i) => (
          <text key={i} x={cx(i)} y={H - pad.b + 12} textAnchor="middle" className="chart-text">{shorten(localizeDigits(name(steps[i]!), digits), 10)}</text>
        ))}
        <AxisTitle text={titles.x} x={pad.l + plotW / 2} y={H - 4} />
        <AxisTitle text={titles.y} x={11} y={pad.t + plotH / 2} rotate />
      </svg>
      <figcaption className="chart-legend">
        {(["increase", "decrease", "total"] as const).filter((k) => present.has(k)).map((k) => (
          <span key={k}><i style={{ background: STEP_COLOR[k] }} />{t(`charts.waterfall.${k}` as MessageKey)}</span>
        ))}
      </figcaption>
    </>
  );
}

function Heatmap({ spec, data, label, digits }: Props) {
  const gradId = useId();
  const t = useT();
  const meta = asHeatmap(data.meta);
  if (!meta || meta.rows.length === 0 || meta.columns.length === 0) return null;
  const { rows, columns, cells, min, max } = meta;
  const lo = min ?? 0;
  const hi = max ?? 0;
  const cellH = rows.length <= 12 ? 22 : 14;
  const pad = { l: 72, r: 12, t: 22, b: 34 };
  const H = Math.min(900, pad.t + pad.b + rows.length * cellH);
  const plotW = W - pad.l - pad.r;
  const cw = plotW / columns.length;
  const ch = (H - pad.t - pad.b) / rows.length;
  const showValues = spec.options.labels === "value" && cw >= 26 && ch >= 12;
  const colLabels = pickLabelIndexes(columns.length, Math.max(1, Math.floor(plotW / 38)));
  const rowLabels = pickLabelIndexes(rows.length, Math.max(1, Math.floor((H - pad.t - pad.b) / 11)));
  const names = data.labels ?? rows;
  const gradient = lo < 0 && hi > 0
    ? [heatFill(lo, lo, hi), heatFill(0, lo, hi), heatFill(hi, lo, hi)]
    : [heatFill(lo, lo, hi), heatFill(hi, lo, hi)];
  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label} style={{ direction: "ltr" }} className="chart-svg">
      <defs>
        <linearGradient id={gradId} x1="0" x2="1" y1="0" y2="0">
          {gradient.map((g, i) => <stop key={i} offset={`${(i / (gradient.length - 1)) * 100}%`} stopColor={g.fill} stopOpacity={g.opacity} />)}
        </linearGradient>
      </defs>
      {cells.map((row, r) => row.map((v, c) => v === null ? (
        <rect key={`${r}-${c}`} x={pad.l + c * cw + 0.5} y={pad.t + r * ch + 0.5} width={cw - 1} height={ch - 1} fill="currentColor" fillOpacity={0.05}>
          <title>{`${names[r]} × ${columns[c]}: ${t("charts.heat.empty")}`}</title>
        </rect>
      ) : (
        <g key={`${r}-${c}`}>
          <rect x={pad.l + c * cw + 0.5} y={pad.t + r * ch + 0.5} width={cw - 1} height={ch - 1} {...heatAttrs(v, lo, hi)}>
            <title>{`${names[r]} × ${columns[c]}: ${num(v, digits)}`}</title>
          </rect>
          {showValues ? (
            <text x={pad.l + c * cw + cw / 2} y={pad.t + r * ch + ch / 2 + 3} textAnchor="middle" className="chart-text chart-value"
              fill={heatFill(v, lo, hi).opacity > 0.6 ? "#fff" : "currentColor"}>{localizeDigits(compact(v), digits)}</text>
          ) : null}
        </g>
      )))}
      {colLabels.map((c) => (
        <text key={`c${c}`} x={pad.l + c * cw + cw / 2} y={pad.t - 6} textAnchor="middle" className="chart-text">{shorten(localizeDigits(columns[c]!, digits), 7)}</text>
      ))}
      {rowLabels.map((r) => (
        <text key={`r${r}`} x={pad.l - 4} y={pad.t + r * ch + ch / 2 + 3} textAnchor="end" className="chart-text">{shorten(localizeDigits(names[r]!, digits), 11)}</text>
      ))}
      <rect x={pad.l} y={H - pad.b + 12} width={plotW} height={7} fill={`url(#${gradId})`} />
      <text x={pad.l} y={H - 2} textAnchor="start" className="chart-text">{localizeDigits(compact(lo), digits)}</text>
      <text x={pad.l + plotW} y={H - 2} textAnchor="end" className="chart-text">{localizeDigits(compact(hi), digits)}</text>
    </svg>
  );
}

const heatAttrs = (v: number, lo: number, hi: number) => {
  const f = heatFill(v, lo, hi);
  return { fill: f.fill, fillOpacity: f.opacity };
};

function Treemap({ data, label, digits }: Props) {
  const meta = asTreemap(data.meta);
  if (!meta || meta.nodes.length === 0) return null;
  const H = 260;
  const area = { x: 0, y: 0, w: W, h: H };
  const outer = squarify(meta.nodes.map((n) => n.value), area);
  const total = meta.total || meta.nodes.reduce((a, n) => a + n.value, 0);
  const pct = (v: number) => `${num((v / total) * 100, digits)}%`;
  const fit = (text: string, w: number) => shorten(localizeDigits(text, digits), Math.max(1, Math.floor(w / 6)));
  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label} style={{ direction: "ltr" }} className="chart-svg">
      {meta.nodes.map((n, i) => {
        const r = inset(outer[i]!, 0.75);
        const head = n.children.length > 0 && r.h >= 40 ? 13 : 0;
        const inner = n.children.length > 0 ? inset({ x: r.x, y: r.y + head, w: r.w, h: r.h - head }, 1.5) : r;
        const kids = n.children.length > 0 ? squarify(n.children.map((c) => c.value), inner) : [];
        return (
          <g key={i}>
            <rect x={r.x} y={r.y} width={r.w} height={r.h} fill={color(i)} fillOpacity={n.children.length ? 0.28 : 0.85}>
              <title>{`${n.name}: ${num(n.value, digits)} (${pct(n.value)})`}</title>
            </rect>
            {kids.map((k, j) => {
              const kr = inset(k, 0.75);
              return (
                <g key={j}>
                  <rect x={kr.x} y={kr.y} width={kr.w} height={kr.h} fill={color(i)} fillOpacity={0.55 + 0.35 * (1 - j / Math.max(1, kids.length))}>
                    <title>{`${n.name} / ${n.children[j]!.name}: ${num(n.children[j]!.value, digits)} (${pct(n.children[j]!.value)})`}</title>
                  </rect>
                  {kr.w >= 36 && kr.h >= 16 ? <text x={kr.x + 3} y={kr.y + 11} className="chart-text chart-pie-label">{fit(n.children[j]!.name, kr.w - 6)}</text> : null}
                </g>
              );
            })}
            {r.w >= 34 && (head > 0 ? r.h >= 40 : r.h >= 16) ? (
              <text x={r.x + 3} y={r.y + 11} className={head > 0 ? "chart-text chart-axis-title" : "chart-text chart-pie-label"}>{fit(n.name, r.w - 6)}</text>
            ) : null}
            {head === 0 && n.children.length === 0 && r.w >= 44 && r.h >= 30 ? (
              <text x={r.x + 3} y={r.y + 23} className="chart-text chart-pie-label">{localizeDigits(compact(n.value), digits)}</text>
            ) : null}
          </g>
        );
      })}
    </svg>
  );
}

function Histogram({ spec, data, label, digits }: Props) {
  const meta = asHistogram(data.meta);
  if (!meta || meta.counts.length === 0) return null;
  const { edges, counts, total } = meta;
  const values = data.series[0]?.values.map((v) => v ?? 0) ?? counts;
  const titles = spec.options.axis_titles ?? {};
  const H = 220;
  const pad = { l: 44 + (titles.y ? 14 : 0), r: 12, t: 12, b: 32 + (titles.x ? 14 : 0) };
  const plotW = W - pad.l - pad.r;
  const plotH = H - pad.t - pad.b;
  const lo = edges[0]!;
  const hi = edges[edges.length - 1]!;
  const ya = niceTicks(0, Math.max(...values, 1));
  const px = (x: number) => pad.l + ((x - lo) / (hi - lo || 1)) * plotW;
  const py = (y: number) => pad.t + (1 - (y - ya.lo) / (ya.hi - ya.lo || 1)) * plotH;
  const suffix = meta.percent ? "%" : "";
  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label} style={{ direction: "ltr" }} className="chart-svg">
      {ya.ticks.map((tk) => (
        <g key={`y${tk}`}>
          <line x1={pad.l} x2={W - pad.r} y1={py(tk)} y2={py(tk)} className="chart-grid" />
          <text x={pad.l - 4} y={py(tk) + 3} textAnchor="end" className="chart-text">{localizeDigits(compact(tk), digits)}{suffix}</text>
        </g>
      ))}
      {values.map((v, i) => (
        <rect key={i} x={px(edges[i]!) + 0.5} y={py(v)} width={Math.max(0.5, px(edges[i + 1]!) - px(edges[i]!) - 1)} height={Math.max(0, py(0) - py(v))} fill={color(0)}>
          <title>{`${data.categories[i]}: ${num(counts[i]!, digits)}${total ? ` (${num((counts[i]! / total) * 100, digits)}%)` : ""}`}</title>
        </rect>
      ))}
      {ticksWithin(lo, hi, 6).map((tk) => (
        <text key={`x${tk}`} x={px(tk)} y={H - pad.b + 12} textAnchor="middle" className="chart-text">{localizeDigits(compact(tk), digits)}</text>
      ))}
      <AxisTitle text={titles.x} x={pad.l + plotW / 2} y={H - 4} />
      <AxisTitle text={titles.y} x={11} y={pad.t + plotH / 2} rotate />
    </svg>
  );
}

function BoxPlot({ spec, data, label, digits }: Props) {
  const t = useT();
  const meta = asBoxes(data.meta);
  if (!meta || meta.boxes.length === 0) return null;
  const boxes = meta.boxes;
  const titles = spec.options.axis_titles ?? {};
  const H = 220;
  const pad = { l: 44 + (titles.y ? 14 : 0), r: 12, t: 12, b: 32 + (titles.x ? 14 : 0) };
  const plotW = W - pad.l - pad.r;
  const plotH = H - pad.t - pad.b;
  const reach = boxes.flatMap((b) => [b.whisker_low, b.whisker_high, ...b.outliers]);
  const ya = niceTicks(Math.min(...reach), Math.max(...reach));
  const py = (y: number) => pad.t + (1 - (y - ya.lo) / (ya.hi - ya.lo || 1)) * plotH;
  const band = plotW / boxes.length;
  const bw = Math.min(44, band * 0.6);
  const cx = (i: number) => pad.l + (i + 0.5) * band;
  const names = pickLabelIndexes(boxes.length, Math.max(1, Math.floor(plotW / 46)));
  const tip = (b: (typeof boxes)[number]) => [b.category, `${t("charts.stat.count")}: ${num(b.n, digits)}`, `${t("charts.stat.max")}: ${num(b.max, digits)}`,
    `${t("charts.stat.q3")}: ${num(b.q3, digits)}`, `${t("charts.stat.median")}: ${num(b.median, digits)}`, `${t("charts.stat.q1")}: ${num(b.q1, digits)}`,
    `${t("charts.stat.min")}: ${num(b.min, digits)}`].join("\n");
  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label} style={{ direction: "ltr" }} className="chart-svg">
      {ya.ticks.map((tk) => (
        <g key={`y${tk}`}>
          <line x1={pad.l} x2={W - pad.r} y1={py(tk)} y2={py(tk)} className="chart-grid" />
          <text x={pad.l - 4} y={py(tk) + 3} textAnchor="end" className="chart-text">{localizeDigits(compact(tk), digits)}</text>
        </g>
      ))}
      {boxes.map((b, i) => (
        <g key={i} className="chart-box">
          <title>{tip(b)}</title>
          <line x1={cx(i)} x2={cx(i)} y1={py(b.whisker_high)} y2={py(b.q3)} stroke={color(i)} strokeWidth={1.5} />
          <line x1={cx(i)} x2={cx(i)} y1={py(b.q1)} y2={py(b.whisker_low)} stroke={color(i)} strokeWidth={1.5} />
          <line x1={cx(i) - bw / 4} x2={cx(i) + bw / 4} y1={py(b.whisker_high)} y2={py(b.whisker_high)} stroke={color(i)} strokeWidth={1.5} />
          <line x1={cx(i) - bw / 4} x2={cx(i) + bw / 4} y1={py(b.whisker_low)} y2={py(b.whisker_low)} stroke={color(i)} strokeWidth={1.5} />
          <rect x={cx(i) - bw / 2} y={py(b.q3)} width={bw} height={Math.max(1, py(b.q1) - py(b.q3))} fill={color(i)} fillOpacity={0.3} stroke={color(i)} strokeWidth={1.5} />
          <line x1={cx(i) - bw / 2} x2={cx(i) + bw / 2} y1={py(b.median)} y2={py(b.median)} stroke={color(i)} strokeWidth={2.5} />
          {b.outliers.map((o, k) => <circle key={k} cx={cx(i)} cy={py(o)} r={2.5} fill="none" stroke={color(i)} strokeWidth={1.2} />)}
        </g>
      ))}
      {names.map((i) => (
        <text key={i} x={cx(i)} y={H - pad.b + 12} textAnchor="middle" className="chart-text">{shorten(localizeDigits(boxes[i]!.category, digits), 12)}</text>
      ))}
      <AxisTitle text={titles.x} x={pad.l + plotW / 2} y={H - 4} />
      <AxisTitle text={titles.y} x={11} y={pad.t + plotH / 2} rotate />
    </svg>
  );
}

function Cartesian({ spec, data, label, digits }: Props) {
  const horizontal = spec.type === "bar" && spec.options.orientation === "horizontal";
  const mode = stackMode(spec);
  const n = data.categories.length;
  const values = data.series.map((s) => s.values);
  const names = data.labels ?? data.categories.map(String);
  const segs = buildSegments(values, mode);
  const { lo, hi } = valueRange(segs, mode, spec.type !== "line");
  const axis = niceTicks(lo, hi);
  const titles = spec.options.axis_titles ?? {};
  const k = data.series.length;
  const H = horizontal ? Math.min(900, Math.max(220, 56 + n * Math.max(14, k * 10 + 6))) : 220;
  const tight = !horizontal && (W - 56) / n < 60; // labels would touch: they are turned
  const pad = {
    l: horizontal ? 84 : 44 + (titles.y ? 14 : 0), r: 12, t: 12,
    b: (horizontal ? 24 : tight ? 58 : 32) + (titles.x ? 14 : 0),
  };
  const Wd = horizontal ? W : Math.max(W, pad.l + pad.r + n * 14);
  const plotW = Wd - pad.l - pad.r;
  const plotH = H - pad.t - pad.b;
  const span = axis.hi - axis.lo || 1;
  const vpos = (v: number) => (horizontal ? pad.l + ((v - axis.lo) / span) * plotW : pad.t + (1 - (v - axis.lo) / span) * plotH);
  const band = (horizontal ? plotH : plotW) / n;
  const cpos = (i: number) => (horizontal ? pad.t : pad.l) + (i + 0.5) * band;
  const pct = mode === "percent";
  const tickText = (v: number) => localizeDigits(compact(v), digits) + (pct ? "%" : "");
  const tip = (i: number, s: number, seg: Seg) => {
    const share = pct ? ` (${num(seg.hi - seg.lo, digits)}%)` : "";
    return `${names[i]} — ${data.series[s]!.name}: ${num(seg.v, digits)}${share}`;
  };
  const showLabels = spec.options.labels !== undefined && spec.options.labels !== "none" && n * k <= 24;
  const absTotals = values.map((s) => s.reduce<number>((a, v) => a + Math.abs(v ?? 0), 0));
  const labelText = (seg: Seg, si: number) => {
    if (pct) return `${localizeDigits(compact(seg.hi - seg.lo), digits)}%`;
    if (spec.options.labels === "percent") return `${localizeDigits(((Math.abs(seg.v) / (absTotals[si] || 1)) * 100).toFixed(0), digits)}%`;
    return localizeDigits(compact(seg.v), digits);
  };
  // every category keeps its label (never every other one): horizontal bars grow taller, vertical charts turn the
  // labels when they get tight and scroll sideways when they would touch
  const cats = Array.from({ length: n }, (_, i) => i);
  const turn = tight;
  const maxChars = horizontal ? 14 : turn ? 22 : 12;
  const shapes: ReactElement[] = [];

  data.series.forEach((_, si) => {
    const c = color(si);
    if (spec.type === "bar") {
      const grouped = mode === "none";
      const bw = grouped ? (band * 0.8) / k : band * 0.7;
      segs[si]!.forEach((seg, i) => {
        if (!seg) return;
        const off = grouped ? -band * 0.4 + si * bw : -bw / 2;
        const a = vpos(seg.lo);
        const b = vpos(seg.hi);
        const geo = horizontal
          ? { x: Math.min(a, b), y: cpos(i) + off, width: Math.abs(b - a), height: bw }
          : { x: cpos(i) + off, y: Math.min(a, b), width: bw, height: Math.abs(b - a) };
        shapes.push(<rect key={`b${si}-${i}`} {...geo} fill={c}><title>{tip(i, si, seg)}</title></rect>);
        if (showLabels) {
          const mid = grouped ? (seg.v >= 0 ? seg.hi : seg.lo) : (seg.lo + seg.hi) / 2;
          const tx = horizontal ? vpos(mid) + (grouped ? (seg.v >= 0 ? 3 : -3) : 0) : cpos(i) + off + bw / 2;
          const ty = horizontal ? cpos(i) + off + bw / 2 + 3 : vpos(mid) + (grouped ? (seg.v >= 0 ? -3 : 10) : 3);
          const anchor = horizontal ? (grouped ? (seg.v >= 0 ? "start" : "end") : "middle") : "middle";
          shapes.push(<text key={`l${si}-${i}`} x={tx} y={ty} textAnchor={anchor} className="chart-text chart-value">{labelText(seg, si)}</text>);
        }
      });
      return;
    }
    const edge = (seg: Seg) => (seg.v >= 0 ? seg.hi : seg.lo);
    const base = (seg: Seg) => (seg.v >= 0 ? seg.lo : seg.hi);
    const top = segs[si]!.map((seg, i) => (seg ? { x: cpos(i), y: vpos(edge(seg)), by: vpos(base(seg)) } : null));
    for (const piece of linePieces(top)) {
      const line = piece.map((p, i) => `${i ? "L" : "M"}${p.x},${p.y}`).join(" ");
      if (spec.type === "area" && piece.length > 1) {
        const back = [...piece].reverse().map((p) => `L${p.x},${p.by}`).join(" ");
        shapes.push(<path key={`a${si}-${piece[0]!.x}`} d={`${line} ${back} Z`} fill={c} opacity={0.25} />);
      }
      if (piece.length > 1) shapes.push(<path key={`p${si}-${piece[0]!.x}`} d={line} fill="none" stroke={c} strokeWidth={2} />);
    }
    segs[si]!.forEach((seg, i) => {
      if (!seg) return;
      const alone = !segs[si]![i - 1] && !segs[si]![i + 1];
      if (n <= 40 || alone) {
        shapes.push(<circle key={`m${si}-${i}`} cx={cpos(i)} cy={vpos(edge(seg))} r={alone ? 3 : 2.5} fill={c}><title>{tip(i, si, seg)}</title></circle>);
      }
    });
  });

  return (
    <div className="chart-scroll">
    <svg viewBox={`0 0 ${Wd} ${H}`} role="img" aria-label={label}
      style={{ direction: "ltr", minInlineSize: Wd > W ? Wd : undefined }} className="chart-svg">
      {axis.ticks.map((tk) => (
        <g key={tk}>
          {horizontal
            ? <line x1={vpos(tk)} x2={vpos(tk)} y1={pad.t} y2={H - pad.b} className="chart-grid" />
            : <line x1={pad.l} x2={Wd - pad.r} y1={vpos(tk)} y2={vpos(tk)} className="chart-grid" />}
          {horizontal
            ? <text x={vpos(tk)} y={H - pad.b + 12} textAnchor="middle" className="chart-text">{tickText(tk)}</text>
            : <text x={pad.l - 4} y={vpos(tk) + 3} textAnchor="end" className="chart-text">{tickText(tk)}</text>}
        </g>
      ))}
      {axis.lo < 0 && axis.hi > 0 ? (horizontal
        ? <line x1={vpos(0)} x2={vpos(0)} y1={pad.t} y2={H - pad.b} className="chart-axis" />
        : <line x1={pad.l} x2={Wd - pad.r} y1={vpos(0)} y2={vpos(0)} className="chart-axis" />) : null}
      {shapes}
      {cats.map((i) => {
        const txt = shorten(localizeDigits(names[i]!, digits), maxChars);
        const full = localizeDigits(names[i]!, digits);
        const hint = txt !== full ? <title>{full}</title> : null; // the whole name when it had to be shortened
        if (horizontal) return <text key={i} x={pad.l - 4} y={cpos(i) + 3} textAnchor="end" className="chart-text">{hint}{txt}</text>;
        if (turn) return <text key={i} textAnchor="end" className="chart-text" transform={`translate(${cpos(i) + 3},${H - pad.b + 12}) rotate(-45)`}>{hint}{txt}</text>;
        return <text key={i} x={cpos(i)} y={H - pad.b + 12} textAnchor="middle" className="chart-text">{hint}{txt}</text>;
      })}
      <AxisTitle text={titles.x} x={pad.l + plotW / 2} y={H - 4} />
      <AxisTitle text={titles.y} x={11} y={pad.t + plotH / 2} rotate />
    </svg>
    </div>
  );
}

function Scatter({ spec, data, label, digits }: Props) {
  const xs = data.categories.map(Number);
  const titles = spec.options.axis_titles ?? {};
  const H = 220;
  const pad = { l: 44 + (titles.y ? 14 : 0), r: 12, t: 12, b: 32 + (titles.x ? 14 : 0) };
  const ys = data.series.flatMap((s) => s.values).filter((v): v is number => v !== null);
  const fin = xs.filter(Number.isFinite);
  const xa = niceTicks(Math.min(...fin), Math.max(...fin));
  const ya = niceTicks(ys.length ? Math.min(...ys) : 0, ys.length ? Math.max(...ys) : 1);
  const plotW = W - pad.l - pad.r;
  const plotH = H - pad.t - pad.b;
  const px = (x: number) => pad.l + ((x - xa.lo) / (xa.hi - xa.lo || 1)) * plotW;
  const py = (y: number) => pad.t + (1 - (y - ya.lo) / (ya.hi - ya.lo || 1)) * plotH;
  const small = xs.length <= 300;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label} style={{ direction: "ltr" }} className="chart-svg">
      {ya.ticks.map((tk) => (
        <g key={`y${tk}`}>
          <line x1={pad.l} x2={W - pad.r} y1={py(tk)} y2={py(tk)} className="chart-grid" />
          <text x={pad.l - 4} y={py(tk) + 3} textAnchor="end" className="chart-text">{localizeDigits(compact(tk), digits)}</text>
        </g>
      ))}
      {xa.ticks.map((tk) => (
        <text key={`x${tk}`} x={px(tk)} y={H - pad.b + 12} textAnchor="middle" className="chart-text">{localizeDigits(compact(tk), digits)}</text>
      ))}
      {data.series.map((s, si) => s.values.map((v, i) => v === null || !Number.isFinite(xs[i]!) ? null : (
        <circle key={`${si}-${i}`} cx={px(xs[i]!)} cy={py(v)} r={small ? 3 : 2} fill={color(si)} fillOpacity={small ? 1 : 0.6}>
          <title>{`${s.name}: (${num(xs[i]!, digits)}, ${num(v, digits)})`}</title>
        </circle>
      )))}
      <AxisTitle text={titles.x} x={pad.l + plotW / 2} y={H - 4} />
      <AxisTitle text={titles.y} x={11} y={pad.t + plotH / 2} rotate />
    </svg>
  );
}

function Pie({ spec, data, label, digits }: Props) {
  const values = data.series[0]?.values ?? [];
  const names = data.labels ?? data.categories.map(String);
  const slices = pieSlices(values);
  const H = 220;
  const R = 90;
  const r0 = spec.options.donut ? R * 0.55 : 0;
  const at = (a: number, r: number) => `${W / 2 + r * Math.cos(a)},${H / 2 + r * Math.sin(a)}`;
  const show = spec.options.labels ?? "none";
  const text = (sl: { value: number; fraction: number }) =>
    show === "percent" ? `${localizeDigits((sl.fraction * 100).toFixed(sl.fraction < 0.1 ? 1 : 0), digits)}%` : localizeDigits(compact(sl.value), digits);
  return (
    <>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label} style={{ direction: "ltr" }} className="chart-svg">
        {slices.map((sl) => {
          const whole = slices.length === 1;
          const large = sl.end - sl.start > Math.PI ? 1 : 0;
          const d = whole
            ? `M${W / 2 - R},${H / 2} a${R},${R} 0 1 0 ${2 * R},0 a${R},${R} 0 1 0 ${-2 * R},0${r0 ? ` M${W / 2 - r0},${H / 2} a${r0},${r0} 0 1 1 ${2 * r0},0 a${r0},${r0} 0 1 1 ${-2 * r0},0` : ""}`
            : r0
              ? `M${at(sl.start, R)} A${R},${R} 0 ${large} 1 ${at(sl.end, R)} L${at(sl.end, r0)} A${r0},${r0} 0 ${large} 0 ${at(sl.start, r0)} Z`
              : `M${W / 2},${H / 2} L${at(sl.start, R)} A${R},${R} 0 ${large} 1 ${at(sl.end, R)} Z`;
          const mid = (sl.start + sl.end) / 2;
          const [lx, ly] = at(mid, (R + r0) / 2).split(",").map(Number) as [number, number];
          return (
            <g key={sl.index}>
              <path d={d} fill={color(sl.index)} fillRule="evenodd"><title>{`${names[sl.index]}: ${num(sl.value, digits)} (${num(sl.fraction * 100, digits)}%)`}</title></path>
              {show !== "none" && sl.fraction >= 0.06 ? <text x={lx} y={ly + 3} textAnchor="middle" className="chart-text chart-pie-label">{text(sl)}</text> : null}
            </g>
          );
        })}
      </svg>
      <figcaption className="chart-legend">
        {slices.map((sl) => (
          <span key={sl.index}><i style={{ background: color(sl.index) }} /><bdi>{names[sl.index]}</bdi> <span className="muted">{localizeDigits((sl.fraction * 100).toFixed(1), digits)}%</span></span>
        ))}
      </figcaption>
    </>
  );
}

const NOTE_KEYS: Record<string, MessageKey> = {
  rows_excluded_empty_date: "charts.note.rowsEmptyDate",
  rows_excluded_empty_value: "charts.note.rowsEmptyValue",
  dates_unreadable: "charts.note.datesUnreadable",
  empty_values: "charts.note.emptyValues",
  negative_values: "charts.note.negativeValues",
  categories_limited: "charts.note.categoriesLimited",
  other_merged: "charts.note.otherMerged",
  sampled: "charts.note.sampled",
  extra_series_ignored: "charts.note.extraSeries",
  small_sample: "charts.note.smallSample",
  zero_values: "charts.note.zeroValues",
  totals_unmatched: "charts.note.totalsUnmatched",
  categories_limited_columns: "charts.note.columnsLimited",
  categories_limited_children: "charts.note.childrenLimited",
  other_merged_columns: "charts.note.otherColumns",
  other_merged_children: "charts.note.otherChildren",
  outliers_limited: "charts.note.outliersLimited",
};

/** What the chart left out or summarised, in plain words. Unknown codes from a newer server are skipped. */
export function noteKey(n: ChartNote): MessageKey | undefined {
  const suffix = n.code === "rows_excluded" ? String(n.params.reason) : n.params.axis ? String(n.params.axis) : "";
  return NOTE_KEYS[suffix ? `${n.code}_${suffix}` : n.code] ?? NOTE_KEYS[n.code];
}

function Notes({ notes }: { notes: ChartNote[] }) {
  const t = useT();
  const digits = usePrefs((s) => s.digits);
  const lines = notes.flatMap((n) => {
    const key = noteKey(n);
    if (!key) return [];
    const params: Record<string, string | number> = {};
    for (const [name, v] of Object.entries(n.params)) {
      params[name] = typeof v === "number" ? formatNumber(v, digits, 0) : Array.isArray(v) ? v.join("، ") : String(v);
    }
    return [t(key, params)];
  });
  if (lines.length === 0) return null;
  return <ul className="chart-notes muted">{lines.map((l) => <li key={l}>{l}</li>)}</ul>;
}
