// The ten chart looks the user picks from. The server stores a type plus a few options; a look is one such pair.
import type { ChartSpec } from "@contracts";

export type VariantId =
  | "bar" | "barh" | "bar_stacked" | "bar_percent"
  | "line" | "area" | "area_stacked"
  | "pie" | "donut" | "scatter";

type Options = ChartSpec["options"];

interface Variant {
  type: ChartSpec["type"];
  options: Pick<Options, "stack" | "orientation" | "donut">;
}

export const VARIANTS: Record<VariantId, Variant> = {
  bar: { type: "bar", options: { stack: "none", orientation: "vertical", donut: false } },
  barh: { type: "bar", options: { stack: "none", orientation: "horizontal", donut: false } },
  bar_stacked: { type: "bar", options: { stack: "stacked", orientation: "vertical", donut: false } },
  bar_percent: { type: "bar", options: { stack: "percent", orientation: "vertical", donut: false } },
  line: { type: "line", options: { stack: "none", orientation: "vertical", donut: false } },
  area: { type: "area", options: { stack: "none", orientation: "vertical", donut: false } },
  area_stacked: { type: "area", options: { stack: "stacked", orientation: "vertical", donut: false } },
  pie: { type: "pie", options: { stack: "none", orientation: "vertical", donut: false } },
  donut: { type: "pie", options: { stack: "none", orientation: "vertical", donut: true } },
  scatter: { type: "scatter", options: { stack: "none", orientation: "vertical", donut: false } },
};

export const VARIANT_IDS = Object.keys(VARIANTS) as VariantId[];

/** How the chart is stacked: `stack` wins over the old `stacked` flag. */
export function stackOf(o: Options): "none" | "stacked" | "percent" {
  return o.stack ?? (o.stacked ? "stacked" : "none");
}

/** The look of a chart, or null for kinds that have no look to pick (histogram, box plot, heatmap, treemap, waterfall). */
export function variantOf(spec: Pick<ChartSpec, "type" | "options">): VariantId | null {
  const o = spec.options;
  const stack = stackOf(o);
  if (spec.type === "bar") {
    if (stack === "percent") return "bar_percent";
    if (stack === "stacked") return "bar_stacked";
    return o.orientation === "horizontal" ? "barh" : "bar";
  }
  if (spec.type === "area") return stack === "none" ? "area" : "area_stacked";
  if (spec.type === "pie") return o.donut ? "donut" : "pie";
  return spec.type === "line" || spec.type === "scatter" ? spec.type : null;
}

/** The spec's type and options after choosing a look; other options (legend, labels...) are kept. */
export function withVariant(
  spec: Pick<ChartSpec, "type" | "options">, id: VariantId,
): Pick<ChartSpec, "type" | "options"> {
  const v = VARIANTS[id];
  return { type: v.type, options: { ...spec.options, ...v.options, stacked: v.options.stack !== "none" } };
}
