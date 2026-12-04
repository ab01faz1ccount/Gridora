import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { usePrefs } from "@/state/prefs";
import { useUi } from "@/state/ui";
import { mockApi, ok } from "@/test/mockApi";
import { WorkbookPage } from "../workbook/WorkbookPage";

const SHEET = { id: "s1", name: "Sheet1", index: 0, visible: "visible", row_count: 50, col_count: 5, rtl: false };
const WORKBOOK = { id: "w1", file_id: "f1", name: "book", sheets: [SHEET], defined_names: [], date_system: "1900" };
const DESCRIPTOR = {
  type: "remove_duplicates", label: "ops.remove_duplicates.label", category: "cleaning",
  description: "ops.remove_duplicates.description",
  params_schema: { type: "object", properties: { keep: { type: "string", enum: ["first", "last"], default: "first" } } },
  targets: ["sheet_range"], destructive: true, supports_preview: false,
};
const CATALOG = {
  "ops.remove_duplicates.label": "Remove duplicates", "ops.remove_duplicates.description": "Keeps one of each repeated row",
  "ops.remove_duplicates.keywords": "duplicates", "ops.categories.cleaning": "Cleaning",
};
const FOUND = {
  rows: 120, sampled: false,
  suggestions: [{
    rule: "duplicates", operation: "remove_duplicates", params: { keep: "last" }, columns: [], score: 0.8,
    evidence: { n: 12, share: 0.1 },
  }],
};

let posted: unknown = null;

function start(result: unknown) {
  mockApi({
    "GET /workbooks/w1": () => ok(WORKBOOK),
    "GET /workbooks/w1/sheets/s1/cells?r0=0&c0=0&rows=100&cols=26": () =>
      ok({ sheet_id: "s1", row0: 0, col0: 0, rows: 100, cols: 26, cells: [] }),
    "GET /documents/w1/history?limit=100": () => ok([]),
    "GET /operations": () => ok([DESCRIPTOR]),
    "GET /operations/i18n?locale=en": () => ok(CATALOG),
    "POST /documents/w1/suggestions": (req: unknown) => { posted = req; return ok(result); },
  });
}

beforeEach(() => {
  posted = null;
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(764);
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(528);
  usePrefs.setState({ digits: "latin", locale: "en" });
  useUi.setState({ toasts: [], panel: null, opSeed: null });
});
afterEach(() => vi.restoreAllMocks());

function page() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><WorkbookPage id="w1" /></QueryClientProvider>);
}

describe("data health", () => {
  it("lists what could be improved, with a plain reason and the counts", async () => {
    start(FOUND);
    page();
    await screen.findByRole("searchbox");
    act(() => useUi.getState().setPanel("health"));
    expect(await screen.findByText("Remove duplicate rows")).toBeInTheDocument();
    expect(screen.getByText("12 rows are exact repeats of another row.")).toBeInTheDocument();
    expect(screen.getByText("1 things could be improved in 120 rows.")).toBeInTheDocument();
    expect(posted).not.toBeNull();
  });

  it("says so when the data is tidy", async () => {
    start({ rows: 5, sampled: false, suggestions: [] });
    page();
    await screen.findByRole("searchbox");
    act(() => useUi.getState().setPanel("health"));
    expect(await screen.findByText(/Nothing to fix was found/)).toBeInTheDocument();
  });

  it("opening a suggestion shows the usual operation form with its parameters filled in", async () => {
    start(FOUND);
    page();
    const user = userEvent.setup();
    await screen.findByRole("searchbox");
    act(() => useUi.getState().setPanel("health"));
    await user.click(await screen.findByRole("button", { name: "Open this task" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Apply" })).toBeInTheDocument());
    const values = screen.getAllByRole("combobox").map((el) => (el as HTMLSelectElement).value);
    expect(values).toContain("last"); // the suggested "keep" choice, not the default "first"
    expect(useUi.getState().opSeed).toBeNull(); // taken once
  });
});

describe("data health memory and badge", () => {
  it("shows how many things to check on the task bar and hides one suggestion for next time", async () => {
    window.localStorage.clear();
    start(FOUND);
    page();
    const user = userEvent.setup();
    const badge = await screen.findByRole("button", { name: "Data health: 1" });
    await user.click(badge);
    await user.click(await screen.findByRole("button", { name: "Hide" }));
    expect(await screen.findByText(/Nothing to fix was found/)).toBeInTheDocument();
    expect(JSON.parse(window.localStorage.getItem("gridora.health.hidden.w1") ?? "[]")).toEqual(["duplicates:"]);
    await user.click(screen.getByRole("button", { name: "Show hidden (1)" }));
    expect(await screen.findByText("Remove duplicate rows")).toBeInTheDocument();
  });
});
