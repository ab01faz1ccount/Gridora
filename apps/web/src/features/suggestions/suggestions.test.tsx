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
let unmergePosted: unknown = null;
let merged = 0;

function start(result: unknown, extraOps: unknown[] = []) {
  mockApi({
    "GET /workbooks/w1": () => ok(WORKBOOK),
    "GET /workbooks/w1/sheets/s1/cells?r0=0&c0=0&rows=100&cols=26": () =>
      ok({ sheet_id: "s1", row0: 0, col0: 0, rows: 100, cols: 26, cells: [] }),
    "GET /documents/w1/history?limit=100": () => ok([]),
    "GET /operations": () => ok([DESCRIPTOR, ...extraOps]),
    "GET /operations/i18n?locale=en": () => ok(CATALOG),
    "POST /documents/w1/suggestions": (req: unknown) => { posted = req; return ok(result); },
    "GET /workbooks/w1/sheets/s1/merges?limit=1": () => ok({ total: merged, ranges: [] }),
    "POST /workbooks/w1/sheets/s1/unmerge": (req: unknown) => { unmergePosted = req; merged = 0; return ok({
      history_entry: { seq: 1, label: "history.unmerge", undone: false, created_at: "2026-12-05T00:00:00Z" },
      sheet_id: "s1", cells: [], others: [],
    }); },
  });
}

beforeEach(() => {
  posted = null;
  unmergePosted = null;
  merged = 0;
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
    await screen.findByRole("button", { name: "Work with data" });
    act(() => useUi.getState().setPanel("health"));
    expect(await screen.findByText("Remove duplicate rows")).toBeInTheDocument();
    expect(screen.getByText("12 rows are exact repeats of another row.")).toBeInTheDocument();
    expect(screen.getByText("1 things could be improved in 120 rows.")).toBeInTheDocument();
    expect(posted).not.toBeNull();
  });

  it("says so when the data is tidy", async () => {
    start({ rows: 5, sampled: false, suggestions: [] });
    page();
    await screen.findByRole("button", { name: "Work with data" });
    act(() => useUi.getState().setPanel("health"));
    expect(await screen.findByText(/Nothing to fix was found/)).toBeInTheDocument();
  });

  it("offers one date conversion for every Jalali column, not one card per column", async () => {
    const jal = (c: string) => ({ rule: "jalali_dates", operation: "convert_calendar", params: { column: c, direction: "from_jalali" }, columns: [c], score: 0.7, evidence: { n: 5, share: 1 } });
    start({ rows: 9, sampled: false, suggestions: [jal("a"), jal("b"), jal("c")] },
      [{ ...DESCRIPTOR, type: "convert_calendar", label: "ops.convert_calendar.label", description: "ops.convert_calendar.description" }]);
    page();
    await screen.findByRole("button", { name: "Work with data" });
    act(() => useUi.getState().setPanel("health"));
    expect(await screen.findAllByRole("button", { name: "Open the date form" })).toHaveLength(1);
    expect(await screen.findByText(/3 Jalali date columns found/)).toBeInTheDocument();
  });

  it("opening a suggestion shows the usual operation form with its parameters filled in", async () => {
    start(FOUND);
    page();
    const user = userEvent.setup();
    await screen.findByRole("button", { name: "Work with data" });
    act(() => useUi.getState().setPanel("health"));
    await user.click(await screen.findByRole("button", { name: "Open this task" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Apply" })).toBeInTheDocument());
    const values = screen.getAllByRole("combobox").map((el) => (el as HTMLSelectElement).value);
    expect(values).toContain("last"); // the suggested "keep" choice, not the default "first"
    expect(useUi.getState().opSeed).toBeNull(); // taken once
  });
});

describe("merged cells in the data health panel", () => {
  it("offers to unmerge when the sheet has merges, and asks the server once with fill on", async () => {
    merged = 3;
    start({ rows: 5, sampled: false, suggestions: [] });
    page();
    const user = userEvent.setup();
    await screen.findByRole("button", { name: "Work with data" });
    act(() => useUi.getState().setPanel("health"));
    expect(await screen.findByText(/3 merged ranges in this sheet/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Unmerge and fill" }));
    await waitFor(() => expect(unmergePosted).toMatchObject({ body: { fill: true } }));
    await waitFor(() => expect(screen.queryByText(/merged ranges in this sheet/)).toBeNull());
  });

  it("shows nothing about merges when there are none", async () => {
    start({ rows: 5, sampled: false, suggestions: [] });
    page();
    await screen.findByRole("button", { name: "Work with data" });
    act(() => useUi.getState().setPanel("health"));
    await screen.findByText(/Nothing to fix was found/);
    expect(screen.queryByRole("button", { name: "Unmerge and fill" })).toBeNull();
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

describe("formula check in the data health panel", () => {
  it("lists silent mistakes in the formulas with a way to go to each cell", async () => {
    start({ rows: 5, sampled: false, suggestions: [] });
    mockApi({
      "GET /workbooks/w1": () => ok(WORKBOOK),
      "GET /workbooks/w1/sheets/s1/cells?r0=0&c0=0&rows=100&cols=26": () =>
        ok({ sheet_id: "s1", row0: 0, col0: 0, rows: 100, cols: 26, cells: [] }),
      "GET /documents/w1/history?limit=100": () => ok([]),
      "POST /documents/w1/suggestions": () => ok({ rows: 5, sampled: false, suggestions: [] }),
      "GET /workbooks/w1/sheets/s1/merges?limit=1": () => ok({ total: 0, ranges: [] }),
      "GET /workbooks/w1/sheets/s1/audit": () => ok({
        sheet_id: "s1", scanned: 100, total: 1, truncated: false,
        issues: [{ kind: "hardcoded_number", sheet_id: "s1", r: 3, c: 1, detail: { axis: "column" } }],
      }),
    });
    page();
    await screen.findByRole("button", { name: "Work with data" });
    act(() => useUi.getState().setPanel("health"));
    expect(await screen.findByText("A typed number among formulas")).toBeInTheDocument();
    expect(screen.getByText(/1 cell\(s\) hold a typed number/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Go to B4" })).toBeInTheDocument();
  });
});
