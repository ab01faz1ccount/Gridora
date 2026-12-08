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
const DONE = {
  history_entry: { seq: 1, label: "history.merge", undone: false, created_at: "2026-12-08T00:00:00Z" },
  sheet_id: "s1", cells: [],
};

let posts: unknown[] = [];
let refuse = 0;

function start() {
  posts = [];
  mockApi({
    "GET /workbooks/w1": () => ok(WORKBOOK),
    "GET /workbooks/w1/sheets/s1/cells?r0=0&c0=0&rows=100&cols=26": () =>
      ok({ sheet_id: "s1", row0: 0, col0: 0, rows: 100, cols: 26, cells: [] }),
    "GET /documents/w1/history?limit=100": () => ok([]),
    "GET /workbooks/w1/sheets/s1/validations": () => ok({ sheet_id: "s1", validations: [] }),
    "GET /workbooks/w1/sheets/s1/conditional-formats": () => ok({ sheet_id: "s1", rules: [] }),
    "GET /workbooks/w1/sheets/s1/merges?limit=2000": () => ok({ total: 0, ranges: [] }),
    "POST /workbooks/w1/sheets/s1/merge": (call: Call) => {
      posts.push(call.body);
      const body = call.body as { confirm_clear: boolean };
      if (refuse && !body.confirm_clear) {
        return {
          status: 409,
          body: { error: { code: "operation_conflict", message: "x", details: [{ code: "merge.would_clear", message: "x" }], request_id: "r" } },
        };
      }
      return ok(DONE);
    },
  });
}

beforeEach(() => {
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(764);
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(528);
  usePrefs.setState({ digits: "latin", locale: "en" });
  useUi.setState({ toasts: [], panel: null, opSeed: null });
  localStorage.setItem("gridora.area", "format");
});
afterEach(() => vi.restoreAllMocks());

function page() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><WorkbookPage id="w1" /></QueryClientProvider>);
}

describe("merge cells button", () => {
  it("merges the selection in one request", async () => {
    refuse = 0;
    start();
    page();
    await userEvent.setup().click(await screen.findByRole("button", { name: "Merge cells" }));
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0]).toMatchObject({ base_seq: 0, range: { sheet_id: "s1", r0: 0, c0: 0, r1: 0, c1: 0 }, confirm_clear: false });
  });

  it("asks before clearing other cells, and only then sends the confirmation", async () => {
    refuse = 1;
    start();
    page();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Merge cells" }));
    const ask = await screen.findByRole("alertdialog", { name: "Merge and clear the other cells?" });
    expect(ask).toBeInTheDocument();
    expect(posts).toHaveLength(1);
    await user.click(screen.getByRole("button", { name: "Merge" }));
    await waitFor(() => expect(posts).toHaveLength(2));
    expect(posts[1]).toMatchObject({ confirm_clear: true });
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
  });
});
