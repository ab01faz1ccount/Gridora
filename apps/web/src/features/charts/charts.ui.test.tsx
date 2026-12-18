import type { ChartSpec } from "@contracts";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { parseRoute } from "@/app/routes";
import { usePrefs } from "@/state/prefs";
import { useUi } from "@/state/ui";
import { mockApi, ok } from "@/test/mockApi";
import { ChartPage } from "./ChartPage";
import { ChartsPanel } from "./ChartsPanel";

const WB = "11111111-1111-1111-1111-111111111111";
const CH = "22222222-2222-2222-2222-222222222222";
const SHEET = { id: "s1", name: "Sales", index: 0, visible: "visible" as const, row_count: 10, col_count: 3, rtl: false };
const SPEC: ChartSpec = {
  schema_version: 1, id: CH, document_id: WB, type: "bar", title: "Sales by month", source: { kind: "data_table", table_id: "t" },
  series: [{ value_col: 1 }], options: { stacked: false, legend: true },
};
const DATA = { categories: ["a", "b"], series: [{ name: "n", values: [1, 2] }] };
const wrap = (ui: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);
beforeEach(() => {
  usePrefs.setState({ digits: "latin", locale: "en" });
  useUi.setState({ toasts: [] });
  window.history.replaceState(null, "", "/");
});

describe("routes", () => {
  it("a chart has its own page under its workbook", () => {
    expect(parseRoute(`/workbooks/${WB}/charts/${CH}`)).toEqual({ name: "chart", id: WB, chartId: CH });
    expect(parseRoute("/anything").name).toBe("home");
  });
});

describe("charts popup", () => {
  it("lists the charts made, each with a full-screen button that opens its own page", async () => {
    mockApi({ [`GET /documents/${WB}/charts`]: () => ok([SPEC]) });
    const bounds = { r0: 0, c0: 0, r1: 0, c1: 0 };
    wrap(<ChartsPanel workbookId={WB} sheet={SHEET} bounds={bounds} onClose={() => {}} />);
    const user = userEvent.setup();
    expect(await screen.findByText("Sales by month")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Full screen" }));
    expect(window.location.pathname).toBe(`/workbooks/${WB}/charts/${CH}`);
  });
});

describe("chart page", () => {
  const PROFILE = {
    columns: [
      { index: 0, name: "month", kind: "text", nulls: 0, distinct: 2, looks_like: "category" },
      { index: 1, name: "n", kind: "number", nulls: 0, distinct: 2, looks_like: "measure", default_aggregate: "sum" },
    ],
    suggestions: [],
  };
  it("shows the chart big with the options of its type beside it, and saves them with PUT", async () => {
    const saved: ChartSpec = { ...SPEC, series: [{ name: "n", value_col: 1, category_col: 0, aggregate: "sum" }] };
    const api = mockApi({
      [`GET /documents/${WB}/charts`]: () => ok([saved]),
      [`GET /charts/${CH}/data`]: () => ok(DATA),
      [`POST /documents/${WB}/charts/profile`]: () => ok(PROFILE),
      [`POST /documents/${WB}/charts/preview`]: () => ok(DATA),
      [`PUT /charts/${CH}`]: () => ok(SPEC),
    });
    wrap(<ChartPage workbookId={WB} chartId={CH} />);
    const user = userEvent.setup();
    expect(await screen.findByRole("heading", { name: "Sales by month" })).toBeInTheDocument();
    expect(await screen.findAllByRole("img", { name: "Sales by month" })).not.toHaveLength(0);
    // the options of a bar chart are open: title, orientation, labels, legend...
    const title = await screen.findByLabelText("Title");
    await user.clear(title);
    await user.type(title, "Renamed");
    await user.selectOptions(screen.getByLabelText("Direction"), "horizontal");
    await user.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(api.calls.some((c) => c.method === "PUT")).toBe(true));
    const sent = api.calls.find((c) => c.method === "PUT")!.body as ChartSpec;
    expect(sent.title).toBe("Renamed");
    expect(sent.options.orientation).toBe("horizontal");
    expect(sent.id).toBe(CH);
  });

  it("settings come in levels: basic first, advanced adds labels and legend, professional adds type and column types", async () => {
    mockApi({
      [`GET /documents/${WB}/charts`]: () => ok([SPEC]),
      [`GET /charts/${CH}/data`]: () => ok(DATA),
      [`POST /documents/${WB}/charts/profile`]: () => ok(PROFILE),
      [`POST /documents/${WB}/charts/preview`]: () => ok(DATA),
    });
    wrap(<ChartPage workbookId={WB} chartId={CH} />);
    const user = userEvent.setup();
    expect(await screen.findByLabelText("Title")).toBeInTheDocument();
    expect(screen.getByText(/^Bar: one column for the categories/)).toBeInTheDocument();
    expect(screen.queryByRole("checkbox", { name: "Show the legend" })).toBeNull();
    expect(screen.queryByText("Column types")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Advanced" }));
    expect(screen.getByRole("checkbox", { name: "Show the legend" })).toBeInTheDocument();
    expect(screen.queryByText("Column types")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Professional" }));
    expect(screen.getByText("Chart type and columns")).toBeInTheDocument();
  });

  it("a column type the person sets is saved with the chart, and the level choice is remembered", async () => {
    const saved: ChartSpec = { ...SPEC, series: [{ name: "n", value_col: 1, category_col: 0, aggregate: "sum" }] };
    const api = mockApi({
      [`GET /documents/${WB}/charts`]: () => ok([saved]),
      [`GET /charts/${CH}/data`]: () => ok(DATA),
      [`POST /documents/${WB}/charts/profile`]: () => ok(PROFILE),
      [`POST /documents/${WB}/charts/preview`]: () => ok(DATA),
      [`PUT /charts/${CH}`]: () => ok(SPEC),
    });
    wrap(<ChartPage workbookId={WB} chartId={CH} />);
    const user = userEvent.setup();
    await screen.findByLabelText("Title");
    await user.click(screen.getByRole("button", { name: "Professional" }));
    await user.click(screen.getByText("Chart type and columns"));
    await user.selectOptions(within(screen.getByText("Column types").closest("fieldset")!).getByLabelText("n"), "continuous");
    await waitFor(() => expect(screen.getByRole("button", { name: "Save changes" })).toBeEnabled());
    await user.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(api.calls.some((c) => c.method === "PUT")).toBe(true));
    expect((api.calls.find((c) => c.method === "PUT")!.body as ChartSpec).options.column_types).toEqual({ 1: "continuous" });
    expect(localStorage.getItem("gridora.chartLevel")).toBe("pro");
  });

  it("a histogram's page offers its own options (ranges, percent), not the bar ones", async () => {
    const hist: ChartSpec = { ...SPEC, type: "histogram", series: [{ value_col: 1 }] };
    mockApi({
      [`GET /documents/${WB}/charts`]: () => ok([hist]),
      [`GET /charts/${CH}/data`]: () => ok(DATA),
      [`POST /documents/${WB}/charts/profile`]: () => ok(PROFILE),
      [`POST /documents/${WB}/charts/preview`]: () => ok(DATA),
    });
    wrap(<ChartPage workbookId={WB} chartId={CH} />);
    expect(await screen.findByLabelText(/Ranges/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Direction")).toBeNull();
  });

  it("a missing chart says so and goes back to the file", async () => {
    mockApi({});
    wrap(<ChartPage workbookId={WB} chartId={CH} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("This chart was not found.");
    await userEvent.click(screen.getByRole("button", { name: "Back to the file" }));
    expect(window.location.pathname).toBe(`/workbooks/${WB}`);
  });
});

describe("workbookSources with a title above the table", () => {
  it("the whole-sheet source starts at the table's header row, not at the title", async () => {
    const { workbookSources } = await import("./ChartsPanel");
    const out = workbookSources(SHEET, { r0: 0, c0: 0, r1: 0, c1: 0 }, (k) => k, 2);
    const whole = out.find((s) => s.id === "sheet")!;
    expect((whole.source as { range: { r0: number } }).range.r0).toBe(2);
  });
});
