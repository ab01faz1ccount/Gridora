// A small SVG chart (bars, line, area, scatter, pie) from the plain `ChartData` the server computes.
// No chart library: the data is small and the output must follow the page's colours and direction.
import type { ChartData, ChartSpec } from "@contracts";
import { stackOf } from "./variants";

const W0 = 360;
const H0 = 220;
const COLORS = ["var(--accent)", "#c2410c", "#15803d", "#7e22ce", "#0e7490", "#a16207"];
const MAX_LABEL = 22;

const nice = (v: number): string => (Math.abs(v) >= 1000 ? `${Math.round(v / 100) / 10}k` : String(Math.round(v * 100) / 100));
const clip = (s: string): string => (s.length > MAX_LABEL ? `${s.slice(0, MAX_LABEL - 1)}…` : s);

export function ChartView({ spec, data }: { spec: ChartSpec; data: ChartData }) {
  const label = spec.title ?? spec.type;
  if (data.categories.length === 0 || data.series.length === 0) return null;
  if (spec.type === "pie") return <Pie label={label} spec={spec} data={data} />;
  const stack = spec.type === "bar" || spec.type === "area" ? stackOf(spec.options) : "none";
  const stacked = stack !== "none";
  const horizontal = spec.type === "bar" && spec.options.orientation === "horizontal";
  const showValues = spec.options.labels === "value";
  const n = data.categories.length;
  const names = data.categories.map((c, i) => String(data.labels?.[i] ?? c));
  const vals = data.series.map((s) => s.values.map((v) => v ?? 0));
  const colTotal = (i: number) => vals.reduce((a, s) => a + Math.abs(s[i] ?? 0), 0) || 1;
  // percent stacking is drawn from the same numbers: each column is scaled to 100
  const v2 = stack === "percent" ? vals.map((s) => s.map((v, i) => (v / colTotal(i)) * 100)) : vals;
  const totals = stacked ? data.categories.map((_, i) => v2.reduce((a, s) => a + (s[i] ?? 0), 0)) : v2.flat();
  const lo = Math.min(0, ...totals);
  const hi = stack === "percent" ? 100 : Math.max(0, ...totals) || 1;
  const fmt = (v: number) => (stack === "percent" ? `${nice(v)}%` : nice(v));
  const ticks = [lo, lo + (hi - lo) / 2, hi];
  const numericX = spec.type === "scatter" ? data.categories.map(Number) : null;
  const geo = horizontal
    ? { W: W0, H: Math.max(H0, n * 26 * Math.max(1, stacked ? 1 : data.series.length * 0.6) + 40), l: 120, r: 24, t: 12, b: 24 }
    : { W: Math.max(W0, n * 34 + 70), H: H0 + 40, l: 44, r: 12, t: 12, b: numericX ? 28 : 78 };
  const { W, H } = geo;
  const plotW = W - geo.l - geo.r;
  const plotH = H - geo.t - geo.b;
  const sv = (v: number) => (horizontal ? geo.l + ((v - lo) / (hi - lo)) * plotW : geo.t + (1 - (v - lo) / (hi - lo)) * plotH);
  const xlo = numericX ? Math.min(...numericX) : 0;
  const xhi = numericX ? Math.max(...numericX) || 1 : 1;
  const band = (horizontal ? plotH : plotW) / n;
  const sx = (i: number) =>
    numericX ? geo.l + ((numericX[i]! - xlo) / (xhi - xlo || 1)) * plotW : geo.l + ((i + 0.5) / n) * plotW;
  const rotate = !horizontal && !numericX && band < 60;
  const baseOf = (k: number, i: number) => (stacked ? v2.slice(0, k).reduce((a, x) => a + (x[i] ?? 0), 0) : 0);
  return (
    <figure className="chart">
      <div className="chart-scroll">
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label} style={{ direction: "ltr", minInlineSize: W > W0 ? W : undefined }} className="chart-svg">
          {ticks.map((tk) =>
            horizontal ? (
              <g key={tk}>
                <line y1={geo.t} y2={H - geo.b} x1={sv(tk)} x2={sv(tk)} className="chart-grid" />
                <text x={sv(tk)} y={H - 8} textAnchor="middle" className="chart-text">{fmt(tk)}</text>
              </g>
            ) : (
              <g key={tk}>
                <line x1={geo.l} x2={W - geo.r} y1={sv(tk)} y2={sv(tk)} className="chart-grid" />
                <text x={geo.l - 4} y={sv(tk) + 4} textAnchor="end" className="chart-text">{fmt(tk)}</text>
              </g>
            ),
          )}
          {data.series.map((s, k) => {
            const color = COLORS[k % COLORS.length];
            if (spec.type === "bar") {
              const per = stacked ? 1 : data.series.length;
              const bw = (band * 0.8) / per;
              return v2[k]!.map((v, i) => {
                const b = baseOf(k, i);
                const off = band * 0.1 + (stacked ? 0 : k * bw);
                const text = `${s.name}: ${vals[k]![i]}`;
                if (horizontal) {
                  const x0 = Math.min(sv(b), sv(b + v));
                  const y = geo.t + i * band + off;
                  return (
                    <g key={`${k}-${i}`}>
                      <rect x={x0} y={y} width={Math.abs(sv(b + v) - sv(b))} height={bw} fill={color}><title>{text}</title></rect>
                      {showValues ? <text x={Math.max(sv(b), sv(b + v)) + 3} y={y + bw / 2 + 3} className="chart-text">{nice(vals[k]![i]!)}</text> : null}
                    </g>
                  );
                }
                const x = geo.l + i * band + off;
                return (
                  <g key={`${k}-${i}`}>
                    <rect x={x} y={Math.min(sv(b + v), sv(b))} width={bw} height={Math.abs(sv(b) - sv(b + v))} fill={color}><title>{text}</title></rect>
                    {showValues ? <text x={x + bw / 2} y={Math.min(sv(b + v), sv(b)) - 3} textAnchor="middle" className="chart-text">{nice(vals[k]![i]!)}</text> : null}
                  </g>
                );
              });
            }
            if (spec.type === "scatter") {
              return v2[k]!.map((v, i) => <circle key={`${k}-${i}`} cx={sx(i)} cy={sv(v)} r={3} fill={color}><title>{`${s.name}: ${v}`}</title></circle>);
            }
            const pts = v2[k]!.map((v, i) => [sx(i), sv(baseOf(k, i) + v)] as const);
            const line = pts.map(([x, y], i) => `${i ? "L" : "M"}${x},${y}`).join(" ");
            return (
              <g key={k}>
                {spec.type === "area" ? <path d={`${line} L${pts[pts.length - 1]![0]},${sv(0)} L${pts[0]![0]},${sv(0)} Z`} fill={color} opacity={0.25} /> : null}
                <path d={line} fill="none" stroke={color} strokeWidth={2} />
                {showValues ? pts.map(([x, y], i) => <text key={i} x={x} y={y - 5} textAnchor="middle" className="chart-text">{nice(vals[k]![i]!)}</text>) : null}
              </g>
            );
          })}
          {numericX
            ? [0, n - 1].map((i) => <text key={i} x={sx(i)} y={H - 10} textAnchor="middle" className="chart-text">{clip(names[i]!)}</text>)
            : names.map((nm, i) =>
                horizontal ? (
                  <text key={i} x={geo.l - 6} y={geo.t + i * band + band / 2 + 3} textAnchor="end" className="chart-text"><title>{nm}</title>{clip(nm)}</text>
                ) : rotate ? (
                  <text key={i} textAnchor="end" className="chart-text" transform={`translate(${sx(i) + 3},${H - geo.b + 12}) rotate(-45)`}><title>{nm}</title>{clip(nm)}</text>
                ) : (
                  <text key={i} x={sx(i)} y={H - geo.b + 16} textAnchor="middle" className="chart-text"><title>{nm}</title>{clip(nm)}</text>
                ),
              )}
        </svg>
      </div>
      {spec.options.legend && data.series.length > 1 ? (
        <figcaption className="chart-legend">
          {data.series.map((s, k) => <span key={k}><i style={{ background: COLORS[k % COLORS.length] }} />{s.name}</span>)}
        </figcaption>
      ) : null}
    </figure>
  );
}

function Pie({ label, spec, data }: { label: string; spec: ChartSpec; data: ChartData }) {
  const values = (data.series[0]?.values ?? []).map((v) => Math.max(0, v ?? 0));
  const total = values.reduce((a, b) => a + b, 0) || 1;
  const starts = values.reduce<number[]>((acc, v, i) => [...acc, (acc[i] ?? -Math.PI / 2) + (v / total) * Math.PI * 2], [-Math.PI / 2]);
  const R = 90;
  return (
    <figure className="chart">
      <svg viewBox={`0 0 ${W0} ${H0}`} role="img" aria-label={label} style={{ direction: "ltr" }} className="chart-svg">
        {values.map((v, i) => {
          const a0 = starts[i]!;
          const angle = starts[i + 1]!;
          const large = angle - a0 > Math.PI ? 1 : 0;
          const p = (a: number) => `${W0 / 2 + R * Math.cos(a)},${H0 / 2 + R * Math.sin(a)}`;
          const d = values.length === 1 ? `M${W0 / 2 - R},${H0 / 2} a${R},${R} 0 1 0 ${2 * R},0 a${R},${R} 0 1 0 ${-2 * R},0`
            : `M${W0 / 2},${H0 / 2} L${p(a0)} A${R},${R} 0 ${large} 1 ${p(angle)} Z`;
          return <path key={i} d={d} fill={COLORS[i % COLORS.length]}><title>{`${String(data.categories[i])}: ${v}`}</title></path>;
        })}
        {spec.options.donut ? <circle cx={W0 / 2} cy={H0 / 2} r={R * 0.55} className="chart-hole" /> : null}
        {spec.options.labels && spec.options.labels !== "none"
          ? values.map((v, i) => {
              const mid = (starts[i]! + starts[i + 1]!) / 2;
              const r = R * (spec.options.donut ? 0.78 : 0.62);
              const txt = spec.options.labels === "percent" ? `${Math.round((v / total) * 100)}%` : nice(v);
              return v > 0 ? <text key={i} x={W0 / 2 + r * Math.cos(mid)} y={H0 / 2 + r * Math.sin(mid) + 3} textAnchor="middle" className="chart-text chart-on-fill">{txt}</text> : null;
            })
          : null}
      </svg>
      <figcaption className="chart-legend">
        {data.categories.map((c, i) => <span key={i}><i style={{ background: COLORS[i % COLORS.length] }} />{String(data.labels?.[i] ?? c)}</span>)}
      </figcaption>
    </figure>
  );
}
