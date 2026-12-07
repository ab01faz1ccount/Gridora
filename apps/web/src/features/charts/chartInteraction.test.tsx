import type { ChartData, ChartSpec } from "@contracts";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { usePrefs } from "@/state/prefs";
import { ChartView } from "./ChartView";

beforeEach(() => usePrefs.setState({ digits: "latin", locale: "en" }));

const spec = (type: ChartSpec["type"], options: Partial<ChartSpec["options"]> = {}): ChartSpec => ({
  schema_version: 1, document_id: "w", type, title: "T", source: { kind: "data_table", table_id: "t" },
  series: [{ value_col: 1 }], options: { stacked: false, legend: true, ...options },
});
const two: ChartData = { categories: ["جنوب", "north", "East"], series: [{ name: "فروش", values: [4, 2, 3] }, { name: "cost", values: [1, 2, 3] }] };

const fig = (c: HTMLElement) => c.querySelector("figure")!;
const bar = (c: HTMLElement, id: string) => c.querySelector(`[data-mk="${id}"]`)!;

describe("chart interaction", () => {
  it("hovering a bar highlights it, mutes the others and shows a tooltip with the series and the value", () => {
    const { container } = render(<ChartView spec={spec("bar")} data={two} />);
    fireEvent.pointerMove(bar(container, "b0-0"), { pointerType: "mouse", clientX: 10, clientY: 10 });
    expect(bar(container, "b0-0").classList.contains("is-focus")).toBe(true);
    expect(fig(container).classList.contains("has-focus")).toBe(true);
    const tip = container.querySelector(".chart-tip")!;
    expect(tip.classList.contains("is-on")).toBe(true);
    expect(tip.textContent).toContain("جنوب");
    expect(tip.textContent).toContain("فروش");
    expect(tip.textContent).toContain("4");
    fireEvent.pointerLeave(fig(container), { pointerType: "mouse" });
    expect(bar(container, "b0-0").classList.contains("is-focus")).toBe(false);
    expect(container.querySelector(".chart-tip.is-on")).toBeNull();
  });

  it("a click selects a mark and it stays selected after the pointer leaves; Clear removes it", () => {
    const { container } = render(<ChartView spec={spec("bar")} data={two} />);
    fireEvent.pointerDown(bar(container, "b1-2"), { pointerType: "mouse" });
    fireEvent.click(bar(container, "b1-2"));
    fireEvent.pointerLeave(fig(container), { pointerType: "mouse" });
    expect(bar(container, "b1-2").classList.contains("is-selected")).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Clear selection" }));
    expect(bar(container, "b1-2").classList.contains("is-selected")).toBe(false);
  });

  it("touch: the first tap shows the tooltip, a second tap on the same mark selects it", () => {
    const { container } = render(<ChartView spec={spec("bar")} data={two} />);
    const m = bar(container, "b0-1");
    fireEvent.pointerDown(m, { pointerType: "touch" });
    fireEvent.click(m);
    expect(container.querySelector(".chart-tip.is-on")).not.toBeNull();
    expect(m.classList.contains("is-selected")).toBe(false);
    fireEvent.pointerDown(m, { pointerType: "touch" });
    fireEvent.click(m);
    expect(m.classList.contains("is-selected")).toBe(true);
    fireEvent.pointerDown(container.querySelector("svg")!, { pointerType: "touch" }); // a tap on the empty plot dismisses
    expect(container.querySelector(".chart-tip.is-on")).toBeNull();
  });

  it("keyboard: arrows walk the marks, Enter selects, Escape clears", () => {
    const { container } = render(<ChartView spec={spec("bar")} data={two} />);
    const f = fig(container);
    fireEvent.keyDown(f, { key: "ArrowRight" });
    expect(bar(container, "b0-0").classList.contains("is-focus")).toBe(true);
    fireEvent.keyDown(f, { key: "ArrowRight" });
    expect(bar(container, "b0-1").classList.contains("is-focus")).toBe(true);
    fireEvent.keyDown(f, { key: "Enter" });
    expect(bar(container, "b0-1").classList.contains("is-selected")).toBe(true);
    fireEvent.keyDown(f, { key: "Escape" });
    expect(container.querySelector(".chart-tip.is-on")).toBeNull();
    expect(bar(container, "b0-1").classList.contains("is-selected")).toBe(false);
  });

  it("a legend entry hides a series, keeps the other colours, and the last series cannot be hidden", () => {
    const { container } = render(<ChartView spec={spec("bar")} data={two} />);
    const colorOf = (id: string) => bar(container, id).getAttribute("fill");
    const second = colorOf("b1-0");
    fireEvent.click(screen.getByRole("button", { name: "فروش" }));
    expect(container.querySelectorAll("[data-mk]")).toHaveLength(3);
    expect(colorOf("b0-0")).toBe(second); // cost keeps its own colour
    expect(screen.getByRole("button", { name: "فروش" }).getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(screen.getByRole("button", { name: "cost" }));
    expect(container.querySelectorAll("[data-mk]")).toHaveLength(3); // refused: one series always stays
    fireEvent.click(screen.getByRole("button", { name: "فروش" }));
    expect(container.querySelectorAll("[data-mk]")).toHaveLength(6);
  });

  it("hovering a legend entry highlights that series only", () => {
    const { container } = render(<ChartView spec={spec("bar")} data={two} />);
    fireEvent.pointerEnter(screen.getByRole("button", { name: "cost" }));
    expect(bar(container, "b1-0").classList.contains("is-focus")).toBe(true);
    expect(bar(container, "b0-0").classList.contains("is-focus")).toBe(false);
    expect(fig(container).classList.contains("has-series-focus")).toBe(true);
  });

  it("a line chart lists every series at the hovered position and draws a guide", () => {
    const { container } = render(<ChartView spec={spec("line")} data={two} />);
    const hit = container.querySelector('[data-mk="c1"]')!;
    fireEvent.pointerMove(hit, { pointerType: "mouse" });
    const tip = container.querySelector(".chart-tip")!.textContent!;
    expect(tip).toContain("north");
    expect(tip).toContain("فروش");
    expect(tip).toContain("cost");
    expect(hit.querySelector(".chart-guide")).not.toBeNull();
  });

  it("pie: a slice tells its share and a legend entry highlights the slice", () => {
    const d: ChartData = { categories: ["a", "b"], series: [{ name: "v", values: [1, 3] }] };
    const { container } = render(<ChartView spec={spec("pie", { donut: true })} data={d} />);
    fireEvent.pointerMove(container.querySelector('[data-mk="s1"]')!, { pointerType: "mouse" });
    expect(container.querySelector(".chart-tip")!.textContent).toContain("75%");
    fireEvent.pointerLeave(fig(container), { pointerType: "mouse" });
    fireEvent.pointerEnter(screen.getAllByRole("button")[0]!);
    expect(container.querySelector('[data-mk="s0"]')!.classList.contains("is-focus")).toBe(true);
    expect(container.textContent).toContain("4"); // the donut's total in the middle
  });

  it("a new chart shape forgets the old selection", () => {
    const { container, rerender } = render(<ChartView spec={spec("bar")} data={two} />);
    fireEvent.pointerDown(bar(container, "b0-0"), { pointerType: "mouse" });
    fireEvent.click(bar(container, "b0-0"));
    rerender(<ChartView spec={spec("line")} data={two} />);
    expect(container.querySelector(".chart-selection")).toBeNull();
  });
});
