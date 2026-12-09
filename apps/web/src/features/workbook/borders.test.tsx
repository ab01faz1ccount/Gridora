import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { usePrefs } from "@/state/prefs";
import { useUi } from "@/state/ui";
import { mockApi, ok, type Call } from "@/test/mockApi";
import { WorkbookPage } from "./WorkbookPage";

const SHEET = { id: "s1", name: "Sheet1", index: 0, visible: "visible", row_count: 50, col_count: 5, rtl: false };
const WORKBOOK = { id: "w1", file_id: "f1", name: "book", sheets: [SHEET], defined_names: [], date_system: "1900" };
let posts: unknown[] = [];

beforeEach(() => {
  posts = [];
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
    "GET /workbooks/w1/sheets/s1/row-heights": () => ok({ sheet_id: "s1", row_heights: {} }),
    "POST /workbooks/w1/sheets/s1/format": (call: Call) => {
      posts.push(call.body);
      return ok({ history_entry: { seq: 1, label: "history.format", undone: false, created_at: "2026-12-09T00:00:00Z" }, sheet_id: "s1", cells: [] });
    },
  });
});
afterEach(() => vi.restoreAllMocks());

function page() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><WorkbookPage id="w1" /></QueryClientProvider>);
}

describe("borders panel", () => {
  it("applies a preset with a line and colour to the selection in one request", async () => {
    page();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Borders" }));
    await user.selectOptions(await screen.findByLabelText("Where"), "outer");
    await user.selectOptions(screen.getByLabelText("Line"), "thick");
    await user.selectOptions(screen.getByLabelText("Colour"), "red");
    await user.click(screen.getByRole("button", { name: "Apply borders" }));
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0]).toMatchObject({
      base_seq: 0, range: { sheet_id: "s1", r0: 0, c0: 0, r1: 0, c1: 0 },
      change: { borders: { preset: "outer", style: "thick", color: "#C00000" } },
    });
  });

  it("offers no line or colour for 'No borders'", async () => {
    page();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Borders" }));
    await user.selectOptions(await screen.findByLabelText("Where"), "none");
    expect(screen.queryByLabelText("Line")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Apply borders" }));
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0]).toMatchObject({ change: { borders: { preset: "none" } } });
  });
});
