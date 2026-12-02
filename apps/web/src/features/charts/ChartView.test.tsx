import type { ChartSpec } from "@contracts";
import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ChartView } from "./ChartView";
import { variantOf, withVariant } from "./variants";

const base: ChartSpec = {
  schema_version: 1, document_id: "d", type: "bar", source: { kind: "data_table", table_id: "t" },
  series: [{ value_col: 1 }], options: { stacked: false, legend: true },
};
const names = Array.from({ length: 40 }, (_, i) => `نام شمارهٔ ${i + 1}`);
const data = { categories: names, series: [{ name: "سن", values: names.map((_, i) => i + 1) }] };

describe("ChartView labels", () => {
  it("shows every category, not every other one (vertical and horizontal)", () => {
    for (const orientation of ["vertical", "horizontal"] as const) {
      const spec = { ...base, options: { ...base.options, orientation } };
      const { container, unmount } = render(<ChartView spec={spec} data={data} />);
      const shown = [...container.querySelectorAll("text title")].map((x) => x.textContent);
      expect(shown).toEqual(names);
      unmount();
    }
  });
  it("draws percent stacking up to 100%", () => {
    const spec = withVariant(base, "bar_percent");
    const two = { categories: ["a"], series: [{ name: "x", values: [1] }, { name: "y", values: [3] }] };
    const { container } = render(<ChartView spec={{ ...base, ...spec }} data={two} />);
    expect(container.textContent).toContain("100%");
  });
});

describe("chart looks", () => {
  it("round-trips every look", () => {
    for (const id of ["bar", "barh", "bar_stacked", "bar_percent", "line", "area", "area_stacked", "pie", "donut", "scatter"] as const) {
      expect(variantOf(withVariant(base, id))).toBe(id);
    }
  });
});
