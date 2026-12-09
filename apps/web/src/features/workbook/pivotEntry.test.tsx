import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { usePrefs } from "@/state/prefs";
import { useUi } from "@/state/ui";
import { mockApi, ok } from "@/test/mockApi";
import { WorkbookPage } from "./WorkbookPage";

const SHEET = { id: "s1", name: "Sheet1", index: 0, visible: "visible", row_count: 50, col_count: 5, rtl: false };
const WORKBOOK = { id: "w1", file_id: "f1", name: "book", sheets: [SHEET], defined_names: [], date_system: "1900" };

beforeEach(() => {
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(764);
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(528);
  usePrefs.setState({ digits: "latin", locale: "en" });
  useUi.setState({ toasts: [], panel: null, opSeed: null });
  localStorage.setItem("gridora.area", "analyze");
  mockApi({
    "GET /workbooks/w1": () => ok(WORKBOOK),
    "GET /workbooks/w1/sheets/s1/cells?r0=0&c0=0&rows=100&cols=26": () =>
      ok({ sheet_id: "s1", row0: 0, col0: 0, rows: 100, cols: 26, cells: [] }),
    "GET /documents/w1/history?limit=100": () => ok([]),
    "GET /workbooks/w1/sheets/s1/validations": () => ok({ sheet_id: "s1", validations: [] }),
    "GET /workbooks/w1/sheets/s1/conditional-formats": () => ok({ sheet_id: "s1", rules: [] }),
  });
});
afterEach(() => vi.restoreAllMocks());

describe("pivot table entry", () => {
  it("opens the task panel from the Pivot table button", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={qc}><WorkbookPage id="w1" /></QueryClientProvider>);
    await userEvent.setup().click(await screen.findByRole("button", { name: "Pivot table" }));
    await waitFor(() => expect(useUi.getState().panel).toBe("operations"));
  });
});
afterEach(() => vi.restoreAllMocks());

describe("pivot table entry", () => {
  it("opens the task panel from the Pivot table button", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={qc}><WorkbookPage id="w1" /></QueryClientProvider>);
    await userEvent.setup().click(await screen.findByRole("button", { name: "Pivot table" }));
    await waitFor(() => expect(useUi.getState().panel).toBe("operations"));
    // the task panel takes the seed once it opens (it is cleared then), so the pivot form is what it opened on
    await waitFor(() => expect(useUi.getState().opSeed).toBeNull());
  });
});
