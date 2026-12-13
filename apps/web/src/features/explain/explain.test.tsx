import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { usePrefs } from "@/state/prefs";
import { useUi } from "@/state/ui";
import { mockApi, ok } from "@/test/mockApi";
import { WorkbookPage } from "../workbook/WorkbookPage";

const SHEET = { id: "s1", name: "Sheet1", index: 0, visible: "visible", row_count: 50, col_count: 5, rtl: false };
const WORKBOOK = { id: "w1", file_id: "f1", name: "book", sheets: [SHEET], defined_names: [], date_system: "1900" };
const EXPLANATION = {
  sheet_id: "s1", r: 0, c: 0, formula: "=VLOOKUP(B1,D1:E3,2,FALSE)", value: { k: "err", e: "#N/A" }, error: "#N/A",
  functions: ["VLOOKUP", "MYSTERY"],
  references: [
    { sheet_id: null, r0: 0, c0: 1, r1: 0, c1: 1, value: { k: "str", s: "سارا " }, cells: 1, blanks: 0, numbers: 0, texts: 1, errors: 0 },
    { sheet_id: null, r0: 0, c0: 3, r1: 2, c1: 4, value: null, cells: 6, blanks: 0, numbers: 3, texts: 3, errors: 0 },
  ],
  causes: [{ kind: "lookup_space", sheet_id: null, r: 0, c: 1, detail: { function: "VLOOKUP" } }],
};

function start(explanation: unknown, cellValue: unknown) {
  mockApi({
    "GET /workbooks/w1": () => ok(WORKBOOK),
    "GET /workbooks/w1/sheets/s1/cells?r0=0&c0=0&rows=100&cols=26": () =>
      ok({ sheet_id: "s1", row0: 0, col0: 0, rows: 100, cols: 26, cells: [{ r: 0, c: 0, v: cellValue, f: "=VLOOKUP(B1,D1:E3,2,FALSE)" }] }),
    "GET /documents/w1/history?limit=100": () => ok([]),
    "GET /workbooks/w1/sheets/s1/cells/0/0/explain": () => ok(explanation),
  });
}

beforeEach(() => {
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

describe("explain a cell", () => {
  it("an error cell offers 'Why this error?' and the panel gives plain reasons, a fix and what the formula does", async () => {
    start(EXPLANATION, { k: "err", e: "#N/A" });
    page();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Why this error?" }));
    expect(await screen.findByText("Explain A1")).toBeInTheDocument();
    expect(screen.getByText(/A value was not found/)).toBeInTheDocument();
    expect(screen.getByText("The value looked up in B1 has an extra space, so it does not match the list.")).toBeInTheDocument();
    expect(screen.getByText("Clean the spaces (Clean text task).")).toBeInTheDocument();
    expect(screen.getByText(/looks a value up in the first column of a table/)).toBeInTheDocument();
    expect(screen.getByText(/a function without a short description/)).toBeInTheDocument();
    expect(screen.getByText(/3 numbers, 3 texts, 0 empty, 0 errors/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Go to B1" })).toBeInTheDocument();
  });

  it("a cell that is not an error has no 'Why this error?' button", async () => {
    start({ ...EXPLANATION, error: null, causes: [] }, { k: "num", n: 3 });
    page();
    await screen.findByRole("button", { name: "Work with data" });
    expect(screen.queryByRole("button", { name: "Why this error?" })).toBeNull();
  });
});

describe("history of a cell", () => {
  it("lists the steps that changed the cell, newest first, with what it held before and after", async () => {
    start(EXPLANATION, { k: "err", e: "#N/A" });
    const cell = (v: unknown) => ({ r: 0, c: 0, v });
    mockApi({
      "GET /workbooks/w1": () => ok(WORKBOOK),
      "GET /workbooks/w1/sheets/s1/cells?r0=0&c0=0&rows=100&cols=26": () =>
        ok({ sheet_id: "s1", row0: 0, col0: 0, rows: 100, cols: 26, cells: [{ r: 0, c: 0, v: { k: "err", e: "#N/A" }, f: "=VLOOKUP(B1,D1:E3,2,FALSE)" }] }),
      "GET /documents/w1/history?limit=100": () => ok([]),
      "GET /workbooks/w1/sheets/s1/cells/0/0/explain": () => ok(EXPLANATION),
      "GET /workbooks/w1/sheets/s1/cells/0/0/history": () => ok({
        sheet_id: "s1", r: 0, c: 0, truncated: false,
        changes: [
          { seq: 3, label: "history.cell_edit", created_at: "2026-12-05T10:00:00Z", undone: false, before: cell({ k: "num", n: 2 }), after: cell({ k: "num", n: 3 }) },
          { seq: 1, label: "history.cell_edit", created_at: "2026-12-05T09:00:00Z", undone: true, before: null, after: cell({ k: "str", s: "North" }) },
        ],
      }),
    });
    page();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Why this error?" }));
    expect(await screen.findByText("History of this cell")).toBeInTheDocument();
    expect(screen.getByText(/from .*2.* to .*3/)).toBeInTheDocument();
    expect(screen.getByText(/from .*\(empty\).* to .*North/)).toBeInTheDocument();
    expect(screen.getByText(/undone/)).toBeInTheDocument();
  });
});
