import type { ChartSpec } from "@contracts";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { parseRoute } from "@/app/routes";
import { usePrefs } from "@/state/prefs";
import { useUi } from "@/state/ui";
import { mockApi, ok } from "@/test/mockApi";
import { BlockCache } from "@/grid/block-cache";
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
  it("the charts already made open in a second popup under the first, with a full-screen button", async () => {
    mockApi({ [`GET /documents/${WB}/charts`]: () => ok([SPEC]) });
    const bounds = { r0: 0, c0: 0, r1: 0, c1: 0 };
    wrap(<ChartsPanel workbookId={WB} sheet={SHEET} bounds={bounds} cache={new BlockCache({ rowCount: 1, colCount: 1, fetchBlock: async () => [] })} onClose={() => {}} />);
    const user = userEvent.setup();
    expect(screen.queryByText("Sales by month")).toBeNull(); // not shown until asked for
    await user.click(await screen.findByRole("button", { name: /Charts made \(1\)/ }));
    const below = screen.getByRole("region", { name: "Charts made" });
    expect(within(below).getByText("Sales by month")).toBeInTheDocument();
    await user.click(within(below).getByRole("button", { name: "Full screen" }));
    expect(window.location.pathname).toBe(`/workbooks/${WB}/charts/${CH}`);
  });
});

describe("chart page", () => {
  it("shows the chart big with its settings and saves them with PUT", async () => {
    const api = mockApi({
      [`GET /documents/${WB}/charts`]: () => ok([SPEC]),
      [`GET /charts/${CH}/data`]: () => ok(DATA),
      [`PUT /charts/${CH}`]: () => ok(SPEC),
    });
    wrap(<ChartPage workbookId={WB} chartId={CH} />);
    const user = userEvent.setup();
    expect(await screen.findByRole("heading", { name: "Sales by month" })).toBeInTheDocument();
    expect(await screen.findByRole("img", { name: "Sales by month" })).toBeInTheDocument();
    const title = screen.getByLabelText("Title");
    await user.clear(title);
    await user.type(title, "Renamed");
    await user.selectOptions(screen.getByLabelText("Kind"), "line");
    await user.click(screen.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(api.calls.some((c) => c.method === "PUT")).toBe(true));
    const sent = api.calls.find((c) => c.method === "PUT")!.body as ChartSpec;
    expect(sent.title).toBe("Renamed");
    expect(sent.type).toBe("line");
    expect(sent.id).toBe(CH);
  });

  it("a missing chart says so and goes back to the file", async () => {
    mockApi({});
    wrap(<ChartPage workbookId={WB} chartId={CH} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("This chart was not found.");
    await userEvent.click(screen.getByRole("button", { name: "Back to the file" }));
    expect(window.location.pathname).toBe(`/workbooks/${WB}`);
  });
});
