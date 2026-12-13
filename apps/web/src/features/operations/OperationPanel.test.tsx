import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { usePrefs } from "@/state/prefs";
import { useUi } from "@/state/ui";
import { mockApi, ok } from "@/test/mockApi";
import { WorkbookPage } from "../workbook/WorkbookPage";

const SHEET = { id: "s1", name: "Sheet1", index: 0, visible: "visible", row_count: 50, col_count: 5, rtl: false };
const WORKBOOK = { id: "w1", file_id: "f1", name: "book", sheets: [SHEET], defined_names: [], date_system: "1900" };
const DESCRIPTOR = {
  type: "remove_duplicates",
  label: "ops.remove_duplicates.label",
  category: "cleaning",
  description: "ops.remove_duplicates.description",
  params_schema: { type: "object", properties: { keep: { type: "string", enum: ["first", "last"], default: "first" } } },
  targets: ["sheet_range"],
  destructive: true,
  supports_preview: false,
};
const CATALOG = {
  "ops.remove_duplicates.label": "Remove duplicates",
  "ops.remove_duplicates.description": "Keeps one of each repeated row",
  "ops.remove_duplicates.keywords": "duplicates, repeated",
  "ops.categories.cleaning": "Cleaning",
};

beforeEach(() => {
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(764);
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(528);
  usePrefs.setState({ digits: "latin", locale: "en" });
  useUi.setState({ toasts: [], panel: null });
  mockApi({
    "GET /workbooks/w1": () => ok(WORKBOOK),
    "GET /workbooks/w1/sheets/s1/cells?r0=0&c0=0&rows=100&cols=26": () =>
      ok({ sheet_id: "s1", row0: 0, col0: 0, rows: 100, cols: 26, cells: [] }),
    "GET /documents/w1/history?limit=100": () => ok([]),
    "GET /operations": () => ok([DESCRIPTOR]),
    "GET /operations/i18n?locale=en": () => ok(CATALOG),
  });
});
afterEach(() => vi.restoreAllMocks());

describe("task bar and operation panel", () => {
  it("the data button lists the tasks and opens its form with the destructive warning", async () => {
    const user = userEvent.setup();
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={qc}><WorkbookPage id="w1" /></QueryClientProvider>);
    await user.click(await screen.findByRole("button", { name: "Work with data" }));
    const item = await screen.findByRole("button", { name: /Remove duplicates/ });
    expect(screen.getAllByText("Changes the data").length).toBeGreaterThan(0);
    await user.click(item);
    await waitFor(() => expect(screen.getByRole("button", { name: "Apply" })).toBeInTheDocument());
  });
});

describe("warnings that carry a fix", () => {
  it("says the warning in the person's language and turns the helping option on with one click", async () => {
    const bodies: Array<{ params?: Record<string, unknown> }> = [];
    const warn = {
      code: "join_cause_edge_space", severity: "info", message: "raw english", location: "k",
      params: { side: "left", rows: 4, option: "trim", value: true, column: "k" },
    };
    mockApi({
      "GET /workbooks/w1": () => ok(WORKBOOK),
      "GET /workbooks/w1/sheets/s1/cells?r0=0&c0=0&rows=100&cols=26": () =>
        ok({ sheet_id: "s1", row0: 0, col0: 0, rows: 100, cols: 26, cells: [] }),
      "GET /documents/w1/history?limit=100": () => ok([]),
      "GET /operations": () => ok([{
        ...DESCRIPTOR, supports_preview: true,
        params_schema: { type: "object", properties: { trim: { type: "boolean", default: false } } },
      }]),
      "GET /operations/i18n?locale=en": () => ok(CATALOG),
      "POST /documents/w1/operations/preview": (req) => {
        const body = req.body as { params?: Record<string, unknown> };
        bodies.push(body);
        const fixed = body.params?.["trim"] === true;
        return ok({ columns: ["k"], rows: [["x"]], total_rows: 1, warnings: fixed ? [] : [warn] });
      },
    });
    const user = userEvent.setup();
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={qc}><WorkbookPage id="w1" /></QueryClientProvider>);
    await user.click(await screen.findByRole("button", { name: "Work with data" }));
    await user.click(await screen.findByRole("button", { name: /Remove duplicates/ }));
    expect(await screen.findByText(/4 of the unmatched rows would match if extra spaces/)).toBeInTheDocument();
    expect(screen.queryByText("raw english")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Turn this on" }));
    await waitFor(() => expect(bodies.at(-1)?.params?.["trim"]).toBe(true));
    await waitFor(() => expect(screen.queryByText(/would match if extra spaces/)).toBeNull());
  });
});

describe("one button for the tasks, and results that are new tables", () => {
  it("has no search box in the page or the panel, and the group button opens its own form", async () => {
    const user = userEvent.setup();
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    mockApi({
      "GET /workbooks/w1": () => ok(WORKBOOK),
      "GET /workbooks/w1/sheets/s1/cells?r0=0&c0=0&rows=100&cols=26": () =>
        ok({ sheet_id: "s1", row0: 0, col0: 0, rows: 100, cols: 26, cells: [] }),
      "GET /documents/w1/history?limit=100": () => ok([]),
      "GET /operations": () => ok([DESCRIPTOR, { ...DESCRIPTOR, type: "group_aggregate", label: "ops.group_aggregate.label", destructive: false }]),
      "GET /operations/i18n?locale=en": () => ok({ ...CATALOG, "ops.group_aggregate.label": "Group and summarize", "ops.group_aggregate.description": "Groups rows" }),
    });
    render(<QueryClientProvider client={qc}><WorkbookPage id="w1" /></QueryClientProvider>);
    await user.click(await screen.findByRole("button", { name: "Work with data" }));
    expect(await screen.findByRole("button", { name: /Remove duplicates/ })).toBeInTheDocument();
    expect(screen.queryByRole("searchbox")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Close panel" }));
    await user.click(screen.getByRole("tab", { name: "Analyze" }));
    await user.click(screen.getByRole("button", { name: "Group and total" }));
    expect(await screen.findByRole("heading", { name: "Group and summarize" })).toBeInTheDocument();
  });

  it("takes a new-table answer as done (it is not a job to wait for) and says where the table is", async () => {
    const user = userEvent.setup();
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    let jobAsked = false;
    mockApi({
      "GET /workbooks/w1": () => ok(WORKBOOK),
      "GET /workbooks/w1/sheets/s1/cells?r0=0&c0=0&rows=100&cols=26": () =>
        ok({ sheet_id: "s1", row0: 0, col0: 0, rows: 100, cols: 26, cells: [] }),
      "GET /documents/w1/history?limit=100": () => ok([]),
      "GET /operations": () => ok([{ ...DESCRIPTOR, destructive: false }]),
      "GET /operations/i18n?locale=en": () => ok(CATALOG),
      "POST /documents/w1/operations": () => ok({ table: { id: "t1", name: "Filter - book" } }),
      "GET /jobs/undefined": () => { jobAsked = true; return ok({}); },
    });
    render(<QueryClientProvider client={qc}><WorkbookPage id="w1" /></QueryClientProvider>);
    await user.click(await screen.findByRole("button", { name: "Work with data" }));
    await user.click(await screen.findByRole("button", { name: /Remove duplicates/ }));
    await user.click(await screen.findByRole("button", { name: "Apply" }));
    await waitFor(() => expect(useUi.getState().toasts.some((x) => x.text.includes("Filter - book"))).toBe(true));
    expect(jobAsked).toBe(false);
    expect(useUi.getState().panel).toBe("tables");
  });
});
