import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { usePrefs } from "@/state/prefs";
import { useUi } from "@/state/ui";
import { mockApi, ok, type Call } from "@/test/mockApi";
import { WorkbookPage } from "./WorkbookPage";

const SHEET = { id: "s1", name: "Sheet1", index: 0, visible: "visible", row_count: 50, col_count: 5, rtl: false };
const WORKBOOK = { id: "w1", file_id: "f1", name: "book", sheets: [SHEET], defined_names: [], date_system: "1900" };
let puts: unknown[] = [];

beforeEach(() => {
  puts = [];
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(764);
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(528);
  usePrefs.setState({ digits: "latin", locale: "en" });
  useUi.setState({ toasts: [], panel: null, opSeed: null });
  localStorage.setItem("gridora.area", "format");
  mockApi({
    "GET /workbooks/w1": () => ok(WORKBOOK),
    "GET /workbooks/w1/sheets/s1/cells?r0=0&c0=0&rows=100&cols=26": () =>
      ok({ sheet_id: "s1", row0: 0, col0: 0, rows: 100, cols: 26, cells: [] }),
    "GET /documents/w1/history?limit=100": () => ok([]),
    "GET /workbooks/w1/sheets/s1/validations": () => ok({ sheet_id: "s1", validations: [] }),
    "GET /workbooks/w1/sheets/s1/conditional-formats": () => ok({ sheet_id: "s1", rules: [] }),
    "GET /workbooks/w1/sheets/s1/row-heights": () => ok({ sheet_id: "s1", row_heights: { 0: 30 } }),
    "PUT /workbooks/w1/sheets/s1/row-heights": (call: Call) => {
      puts.push(call.body);
      return ok({ history_entry: { seq: 1, label: "history.set_row_height", undone: false, created_at: "2026-12-08T00:00:00Z" }, sheet_id: "s1", cells: [] });
    },
  });
});
afterEach(() => vi.restoreAllMocks());

function page() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><WorkbookPage id="w1" /></QueryClientProvider>);
}

describe("row heights", () => {
  it("draws a row at its custom height (points become pixels)", async () => {
    page();
    await waitFor(() => expect(document.querySelector('[data-hdr-r="0"]')).toHaveStyle({ blockSize: "40px" }));
    expect(document.querySelector('[data-hdr-r="1"]')).toHaveStyle({ blockSize: "26px" });
  });

  it("sets the height of the selected row from the panel, in points, as one request", async () => {
    page();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Row height" }));
    const box = await screen.findByLabelText("Height (points)");
    expect(box).toHaveValue("30");
    await user.clear(box);
    await user.type(box, "۴۵");
    await user.click(screen.getByRole("button", { name: "Set height" }));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0]).toEqual({ base_seq: 0, sheet_id: "s1", rows: [0], height: 45 });
  });

  it("refuses a height outside 4-409 and can go back to the default height", async () => {
    page();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Row height" }));
    const box = await screen.findByLabelText("Height (points)");
    await user.clear(box);
    await user.type(box, "900");
    expect(screen.getByRole("button", { name: "Set height" })).toBeDisabled();
    expect(screen.getByRole("alert")).toHaveTextContent("between 4 and 409");
    await user.click(screen.getByRole("button", { name: "Default height" }));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0]).toMatchObject({ rows: [0], height: null });
  });

  it("dragging a row border saves the new height in points when the pointer is released", async () => {
    page();
    await waitFor(() => expect(document.querySelector('[data-hdr-r="1"] .gv-rowgrip')).not.toBeNull());
    const grip = document.querySelector('[data-hdr-r="1"] .gv-rowgrip') as HTMLElement;
    fireEvent.pointerDown(grip, { clientY: 100, button: 0 });
    fireEvent(window, new MouseEvent("pointermove", { clientY: 134 }));      // 26 px + 34 px = 60 px
    fireEvent(window, new MouseEvent("pointerup"));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0]).toEqual({ base_seq: 0, sheet_id: "s1", rows: [1], height: 45 });
  });

  it("double-clicking a row border goes back to the default height", async () => {
    page();
    await waitFor(() => expect(document.querySelector('[data-hdr-r="0"] .gv-rowgrip')).not.toBeNull());
    fireEvent.doubleClick(document.querySelector('[data-hdr-r="0"] .gv-rowgrip') as HTMLElement);
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0]).toMatchObject({ rows: [0], height: null });
  });
});
