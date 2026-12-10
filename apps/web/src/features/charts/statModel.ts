import type { ChartColumnProfile } from "@contracts";

export type StatType = NonNullable<ChartColumnProfile["stat_type"]>;
export const STAT_TYPES: readonly StatType[] = ["nominal", "ordinal", "discrete", "continuous", "temporal", "identifier", "boolean"];
export type Overrides = Readonly<Record<number, StatType>>;

type Looks = NonNullable<ChartColumnProfile["looks_like"]>;
const LOOKS: Record<StatType, Looks> = {
  nominal: "category", ordinal: "category", boolean: "category", temporal: "time",
  discrete: "measure", continuous: "measure", identifier: "identifier",
};

/** The column facts with the person's own choice of statistical type laid over the detected one.
 * Everything downstream (default axis, default aggregate, suggestions) reads the result, so one choice steers it all. */
export function applyOverrides(cols: ChartColumnProfile[], overrides: Overrides): ChartColumnProfile[] {
  if (Object.keys(overrides).length === 0) return cols;
  return cols.map((c) => {
    const o = overrides[c.index];
    if (!o || o === c.stat_type) return c;
    const looks = LOOKS[o];
    return { ...c, stat_type: o, looks_like: looks, default_aggregate: looks === "measure" ? (c.default_aggregate && c.looks_like === "measure" ? c.default_aggregate : "sum") : looks === "identifier" ? "count" : null };
  });
}

export type Hint = "continuousAxis" | "textValues" | "identifierValues" | null;

/** A plain-words warning when a column is used in a role its statistical type does not suit. Never blocks. */
export function hintFor(role: "axis" | "value", c: ChartColumnProfile | undefined, countLike: boolean): Hint {
  if (!c?.stat_type) return null;
  if (role === "axis") return c.stat_type === "continuous" ? "continuousAxis" : null;
  if (countLike) return null;
  if (c.kind === "text" || c.stat_type === "nominal" || c.stat_type === "ordinal" || c.stat_type === "boolean") return "textValues";
  return c.stat_type === "identifier" ? "identifierValues" : null;
}
