import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { usePrefs } from "@/state/prefs";
import { useUi } from "@/state/ui";
import { mockApi, ok, type Call, type Handler } from "@/test/mockApi";
import { WorkbookPage } from "../workbook/WorkbookPage";

const SHEET = { id: "s1", name: "Sheet1", index: 0, visible: "visible", row_count: 50, col_count: 5, rtl: false };
const WORKBOOK = { id: "w1", file_id: "f1", name: "book", sheets: [SHEET], defined_names: [], date_system: "1900" };
const rng = (r0: number, c0: number, r1: number, c1: number) => ({ sheet_id: "s1", r0, c0, r1, c1 });
const RULE = { kind: "cellIs", operator: "greaterThan", formula1: "8", ranges: [rng(0, 0, 9, 0)], fill_color: "#FFC7CE", font_color: "#9C0006", bold: true, editable: true };
const SCALE = { kind: "other", ranges: [rng(0, 1, 9, 1)], raw: "<cfRule/>", editable: false };

let puts: unknown[] = [];
let looks = 0;

function start(rules: unknown[]) {
  puts = [];
  looks = 0;
  const routes: Record<string, Handler> = {
    "GET /workbooks/w1": () => ok(WORKBOOK),
    "GET /workbooks/w1/sheets/s1/cells?r0=0&c0=0&rows=100&cols=26": () =>
      ok({ sheet_id: "s1", row0: 0, col0: 0, rows: 100, cols: 26, cells: [{ r: 0, c: 0, v: { k: "num", n: 12 } }] }),
    "GET /documents/w1/history?limit=100": () => ok([]),
    "GET /workbooks/w1/sheets/s1/validations": () => ok({ sheet_id: "s1", validations: [] }),
    "GET /workbooks/w1/sheets/s1/conditional-formats": () => ok({ sheet_id: "s1", rules }),
    "PUT /workbooks/w1/sheets/s1/conditional-formats": (call: Call) => {
      puts.push(call.body);
      return ok({ history_entry: { seq: 1, label: "history.set_conditional_format", undone: false, created_at: "2026-12-08T00:00:00Z" }, sheet_id: "s1", cells: [] });
    },
  };
  // the window asked for depends on the viewport: any window is answered the same
  mockApi(new Proxy(routes, {
    get(target, key: string) {
      if (key.startsWith("GET /workbooks/w1/sheets/s1/conditional-look?")) {
        return () => {
          looks += 1;
          return ok({ sheet_id: "s1", row0: 0, col0: 0, rows: 50, cols: 8, cells: [{ r: 0, c: 0, fill_color: "#FFC7CE", font_color: "#9C0006", bold: true }] });
        };
      }
      return target[key];
    },
  }));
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

describe("colour rules", () => {
  it("paints the cells the rules colour", async () => {
    start([RULE]);
    page();
    await waitFor(() => expect(document.getElementById("gv-0-0")).toHaveTextContent("12"));
    await waitFor(() => expect(document.getElementById("gv-0-0")).toHaveStyle({ backgroundColor: "#FFC7CE", fontWeight: "700" }));
    expect(looks).toBeGreaterThan(0);
  });

  it("asks for no colours when the sheet has no drawable rule", async () => {
    start([SCALE]);
    page();
    await waitFor(() => expect(document.getElementById("gv-0-0")).toHaveTextContent("12"));
    await new Promise((r) => setTimeout(r, 50));
    expect(looks).toBe(0);
  });

  it("lists the rules, and adds one on the selection in one request", async () => {
    start([RULE, SCALE]);
    page();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Colour rules" }));
    expect(await screen.findByText("Greater than 8")).toBeInTheDocument();
    expect(screen.getByText(/kept as in the file/)).toBeInTheDocument();
    const apply = screen.getByRole("button", { name: "Add this rule" });
    expect(apply).toBeDisabled();
    await user.selectOptions(screen.getByLabelText("Colour a cell when it is"), "between");
    await user.type(screen.getByLabelText("Value"), "5");
    await user.type(screen.getByLabelText("And"), "9");
    await user.selectOptions(screen.getByLabelText("Colour"), "green");
    await user.click(apply);
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0]).toMatchObject({
      base_seq: 0, range: { sheet_id: "s1", r0: 0, c0: 0, r1: 0, c1: 0 },
      rule: { kind: "cellIs", operator: "between", formula1: "5", formula2: "9", fill_color: "#C6EFCE", font_color: "#006100" },
    });
  });

  it("takes the rules off the selection with a null rule", async () => {
    start([RULE]);
    page();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Colour rules" }));
    await user.click(await screen.findByRole("button", { name: "Remove the rules here" }));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0]).toMatchObject({ rule: null });
  });
});
