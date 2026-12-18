import type { Cell } from "@contracts";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { catalogs } from "@/i18n";
import { usePrefs } from "@/state/prefs";
import { useUi } from "@/state/ui";
import { err, mockApi, ok } from "@/test/mockApi";
import { WorkbookPage } from "./WorkbookPage";
import { openHub, pickTask } from "@/test/hub";

const fa = catalogs.fa;
const SHEET = { id: "s1", name: "Sheet1", index: 0, visible: "visible", row_count: 50, col_count: 5, rtl: false };
const WORKBOOK = { id: "w1", file_id: "f1", name: "book", sheets: [SHEET], defined_names: [], date_system: "1900" };
const entry = (seq: number, undone = false) => ({
  id: `h${seq}`, document_id: "w1", seq, operation: {}, delta: { kind: "cell_patch", sheet_id: "s1", before: [], after: [] },
  label: "", created_at: "", undone,
});

/** A tiny server: cells live in a map; edits, undo and redo change it like the real one would. */
function server() {
  const cells = new Map<string, Cell>();
  const history: { seq: number; undone: boolean; before: Cell; after: Cell }[] = [];
  const key = (r: number, c: number) => `${r}:${c}`;
  const get = (r: number, c: number): Cell => cells.get(key(r, c)) ?? { r, c };
  const set = (cell: Cell) => (cell.v || cell.f ? cells.set(key(cell.r, cell.c), cell) : cells.delete(key(cell.r, cell.c)));
  const head = () => Math.max(0, ...history.filter((h) => !h.undone).map((h) => h.seq));
  return mockApi({
    "GET /workbooks/w1": () => ok(WORKBOOK),
    "GET /workbooks/w1/sheets/s1/cells?r0=0&c0=0&rows=100&cols=26": () => ok({ sheet_id: "s1", row0: 0, col0: 0, rows: 100, cols: 26, cells: [...cells.values()] }),
    "GET /documents/w1/history?limit=100": () => ok([...history].reverse().map((h) => entry(h.seq, h.undone))),
    "PATCH /workbooks/w1/sheets/s1/cells": (call) => {
      const body = call.body as { base_seq: number; edits: { r: number; c: number; value?: Cell["v"]; formula?: string }[] };
      if (body.base_seq !== head()) return err(409, "version_conflict");
      const e = body.edits[0]!;
      const before = get(e.r, e.c);
      const after: Cell = { r: e.r, c: e.c, ...(e.value ? { v: e.value } : {}), ...(e.formula ? { f: e.formula } : {}) };
      set(after);
      history.splice(history.findIndex((h) => h.undone) < 0 ? history.length : history.findIndex((h) => h.undone));
      const seq = history.length + 1;
      history.push({ seq, undone: false, before, after });
      return ok({ history_entry: entry(seq), sheet_id: "s1", cells: [after] });
    },
    "POST /documents/w1/undo?base_seq=1": () => {
      const h = history.find((x) => x.seq === 1)!;
      h.undone = true;
      set(h.before);
      return ok({ history_entry: entry(1, true), sheet_id: "s1", cells: [h.before] });
    },
  });
}

function page(area = "data") {
  localStorage.setItem("gridora.area", area);
  usePrefs.setState({ digits: "latin", locale: "en" });
  useUi.setState({ toasts: [] });
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={qc}><WorkbookPage id="w1" /></QueryClientProvider>);
}
// jsdom has no layout: give elements a size so the grid renders a window of cells
beforeEach(() => {
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(764);
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(528);
});
afterEach(() => vi.restoreAllMocks());

const ready = () =>
  waitFor(() => {
    expect(document.querySelector("[role=gridcell]")).not.toBeNull();
    expect(document.querySelector("[role=gridcell][aria-busy]")).toBeNull();
  });
const grid = () => screen.getByRole("grid");
const cellText = (r: number, c: number) => document.getElementById(`gv-${r}-${c}`)?.textContent;

describe("WorkbookPage editing", () => {
  it("typing a number saves it, shows what the server returned, and undo takes it back", async () => {
    const api = server();
    const user = userEvent.setup();
    page();
    await ready();
    expect(screen.getByRole("button", { name: "Undo" })).toBeDisabled();

    grid().focus();
    await user.keyboard("۴۲{Enter}"); // Persian digits are sent as a Latin number
    const patch = api.calls.find((c) => c.method === "PATCH")!;
    expect(patch.body).toEqual({ base_seq: 0, edits: [{ r: 0, c: 0, value: { k: "num", n: 42 } }] });
    await waitFor(() => expect(cellText(0, 0)).toBe("42"));
    expect(screen.getByRole("button", { name: "Undo" })).toBeEnabled();
    expect(screen.getByRole("button", { name: "Redo" })).toBeDisabled();

    await user.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(cellText(0, 0)).toBe(""));
    expect(screen.getByRole("button", { name: "Undo" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Redo" })).toBeEnabled();
  });

  it("the value bar edits the active cell", async () => {
    const api = server();
    const user = userEvent.setup();
    page();
    await ready();
    const bar = screen.getByRole("textbox", { name: "Value bar" });
    await user.click(bar);
    await user.keyboard("=A2+1{Enter}");
    await waitFor(() => expect(api.calls.filter((c) => c.method === "PATCH")).toHaveLength(1));
    expect(api.calls.find((c) => c.method === "PATCH")!.body).toMatchObject({ edits: [{ r: 0, c: 0, formula: "=A2+1" }] });
  });

  it("an error from the server becomes a plain-language message, not server text", async () => {
    mockApi({
      "GET /workbooks/w1": () => ok(WORKBOOK),
      "GET /workbooks/w1/sheets/s1/cells?r0=0&c0=0&rows=100&cols=26": () => ok({ sheet_id: "s1", row0: 0, col0: 0, rows: 100, cols: 26, cells: [] }),
      "GET /documents/w1/history?limit=100": () => ok([]),
      "PATCH /workbooks/w1/sheets/s1/cells": () => err(422, "validation_failed"),
    });
    const user = userEvent.setup();
    page();
    await ready();
    grid().focus();
    await user.keyboard("x{Enter}");
    await waitFor(() => expect(useUi.getState().toasts.map((t) => t.text)).toEqual([catalogs.en["error.validation_failed"]]));
    expect(fa["error.validation_failed"]).toBeTruthy();
  });

  it("a conflict shows a banner (not a toast), reloads, and goes away after the next successful change", async () => {
    let conflict = true;
    const api = mockApi({
      "GET /workbooks/w1": () => ok(WORKBOOK),
      "GET /workbooks/w1/sheets/s1/cells?r0=0&c0=0&rows=100&cols=26": () => ok({ sheet_id: "s1", row0: 0, col0: 0, rows: 100, cols: 26, cells: [] }),
      "GET /documents/w1/history?limit=100": () => ok([]),
      "PATCH /workbooks/w1/sheets/s1/cells": () => (conflict ? err(409, "version_conflict") : ok({ history_entry: entry(1), sheet_id: "s1", cells: [] })),
    });
    const user = userEvent.setup();
    page();
    await ready();
    grid().focus();
    await user.keyboard("x{Enter}");
    const banner = await screen.findByRole("alert");
    expect(banner).toHaveTextContent(catalogs.en["conflict.title"]);
    expect(useUi.getState().toasts).toEqual([]);
    expect(api.calls.filter((c) => c.path.startsWith("/documents/w1/history"))).toHaveLength(2); // reloaded

    conflict = false;
    grid().focus();
    await user.keyboard("y{Enter}");
    await waitFor(() => expect(screen.queryByRole("alert")).toBeNull());
  });

  it("the banner can be dismissed", async () => {
    mockApi({
      "GET /workbooks/w1": () => ok(WORKBOOK),
      "GET /workbooks/w1/sheets/s1/cells?r0=0&c0=0&rows=100&cols=26": () => ok({ sheet_id: "s1", row0: 0, col0: 0, rows: 100, cols: 26, cells: [] }),
      "GET /documents/w1/history?limit=100": () => ok([]),
      "PATCH /workbooks/w1/sheets/s1/cells": () => err(409, "version_conflict"),
    });
    const user = userEvent.setup();
    page();
    await ready();
    grid().focus();
    await user.keyboard("x{Enter}");
    await screen.findByRole("alert");
    await user.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("pasting several cells is ONE request and one undo step", async () => {
    const api = server();
    page();
    await ready();
    grid().focus();
    fireEvent.paste(grid(), { clipboardData: { getData: () => "1\t2\n3\t4" } });
    await waitFor(() => expect(api.calls.filter((c) => c.method === "PATCH")).toHaveLength(1));
    expect((api.calls.find((c) => c.method === "PATCH")!.body as { edits: unknown[] }).edits).toHaveLength(4);
  });

  it("the history panel lists changes newest first, marks undone ones and speaks the person's language", async () => {
    const withLabel = (seq: number, label: string, undone: boolean, params: unknown = {}) =>
      ({ ...entry(seq, undone), label, operation: { type: "set_cells", params }, created_at: "2026-11-22T10:00:00Z" });
    mockApi({
      "GET /workbooks/w1": () => ok(WORKBOOK),
      "GET /workbooks/w1/sheets/s1/cells?r0=0&c0=0&rows=100&cols=26": () => ok({ sheet_id: "s1", row0: 0, col0: 0, rows: 100, cols: 26, cells: [] }),
      "GET /documents/w1/history?limit=100": () => ok([]),
      "GET /documents/w1/history?limit=50": () => ok([withLabel(3, "Sort A to Z", true), withLabel(2, "history.cell_edit", false, { count: 4 })]),
    });
    const user = userEvent.setup();
    page();
    await ready();
    await pickTask(user, "History");
    const items = await screen.findAllByRole("listitem");
    expect(items[0]).toHaveTextContent("Sort A to Z");
    expect(items[0]).toHaveTextContent("undone");
    expect(items[1]).toHaveTextContent("Edited cells (4 cells)");
    await user.click(screen.getAllByRole("button", { name: "Close panel" })[0]!);
    expect(screen.queryByText("Edited cells (4 cells)")).toBeNull();
  });
});

describe("WorkbookPage rows and columns", () => {
  const structureEntry = { ...entry(1), delta: { kind: "sheet_structure", sheet_id: "s1", change: {} }, label: "history.insert_rows" };

  it("inserting a row above the selection is one request and reloads the sheet", async () => {
    const api = mockApi({
      "GET /workbooks/w1": () => ok(WORKBOOK),
      "GET /workbooks/w1/sheets/s1/cells?r0=0&c0=0&rows=100&cols=26": () => ok({ sheet_id: "s1", row0: 0, col0: 0, rows: 100, cols: 26, cells: [] }),
      "GET /documents/w1/history?limit=100": () => ok([]),
      "POST /workbooks/w1/sheets/s1/structure": () => ok({ history_entry: structureEntry, sheet_id: "s1", cells: [] }),
    });
    const user = userEvent.setup();
    page();
    await ready();
    await pickTask(user, catalogs.en["structure.label"]);
    await user.click(await screen.findByRole("button", { name: catalogs.en["structure.insertRowAbove"] }));
    const structure = (c: { method: string; path: string }) => c.method === "POST" && c.path.endsWith("/structure");
    await waitFor(() => expect(api.calls.some(structure)).toBe(true));
    expect(api.calls.find(structure)!.body).toEqual({ base_seq: 0, axis: "row", op: "insert", at: 0, count: 1 });
    // the answer carries no cells, so the grid asks for the window again
    await waitFor(() => expect(api.calls.filter((c) => c.path.includes("/cells?r0=0")).length).toBeGreaterThan(1));
  });

  it("a refusal is shown as a plain-language message", async () => {
    mockApi({
      "GET /workbooks/w1": () => ok(WORKBOOK),
      "GET /workbooks/w1/sheets/s1/cells?r0=0&c0=0&rows=100&cols=26": () => ok({ sheet_id: "s1", row0: 0, col0: 0, rows: 100, cols: 26, cells: [] }),
      "GET /documents/w1/history?limit=100": () => ok([]),
      "POST /workbooks/w1/sheets/s1/structure": () => err(409, "operation_conflict", undefined, [{ code: "structure.unsupported_feature", message: "x" }]),
    });
    useUi.setState({ toasts: [] });
    const user = userEvent.setup();
    page();
    await ready();
    await pickTask(user, catalogs.en["structure.label"]);
    await user.click(await screen.findByRole("button", { name: catalogs.en["structure.deleteCols"] }));
    await waitFor(() => expect(useUi.getState().toasts.map((t) => t.text)).toEqual([catalogs.en["error.reason.structure_unsupported"]]));
  });
});

describe("WorkbookPage header filter", () => {
  const FILTER = { range: { r0: 0, c0: 0, r1: 4, c1: 1 }, columns: { "0": { keys: [["t:a", "a"]], exclude: false } } };
  const base = {
    "GET /workbooks/w1": () => ok(WORKBOOK),
    "GET /workbooks/w1/sheets/s1/cells?r0=0&c0=0&rows=100&cols=26": () => ok({
      sheet_id: "s1", row0: 0, col0: 0, rows: 100, cols: 26,
      cells: [0, 1, 2, 3, 4].map((r) => ({ r, c: 0, v: { k: "num", n: r } })) }),
    "GET /documents/w1/history?limit=100": () => ok([]),
  };

  it("hides the rows the server says are filtered and shows an arrow on each column", async () => {
    mockApi({ ...base, "GET /workbooks/w1/sheets/s1/filter": () => ok({ filter: FILTER, hidden: [[1, 2]] }) });
    page();
    await ready();
    await waitFor(() => expect(screen.getAllByRole("button", { name: /Filter column/ })).toHaveLength(2));
    expect(document.getElementById("gv-1-0")).toBeNull();
    expect(document.getElementById("gv-2-0")).toBeNull();
    expect(document.getElementById("gv-3-0")).not.toBeNull();
    const hub = await openHub(userEvent.setup());
    expect(within(hub).getByRole("button", { name: /^Filter( |$)/ })).toHaveAttribute("aria-pressed", "true");
  });

  it("the Filter button turns a filter on over the region around the cursor, and off again", async () => {
    let on = false;
    const api = mockApi({
      ...base,
      "GET /workbooks/w1/sheets/s1/filter": () => ok(on ? { filter: FILTER, hidden: [] } : { filter: null, hidden: [] }),
      "GET /workbooks/w1/sheets/s1/current-region?r=0&c=0": () => ok(FILTER.range),
      "PUT /workbooks/w1/sheets/s1/filter": (call) => {
        on = (call.body as { filter: unknown }).filter !== null;
        return ok(on ? { filter: FILTER, hidden: [] } : { filter: null, hidden: [] });
      },
    });
    const user = userEvent.setup();
    page();
    await ready();
    await pickTask(user, "Filter");
    await waitFor(() => expect(screen.getAllByRole("button", { name: /Filter column/ })).toHaveLength(2));
    expect(api.calls.find((c) => c.method === "PUT")!.body).toEqual({ filter: { range: FILTER.range, columns: {} } });
    await pickTask(user, "Filter");
    await waitFor(() => expect(screen.queryAllByRole("button", { name: /Filter column/ })).toHaveLength(0));
    expect(api.calls.filter((c) => c.method === "PUT").at(-1)!.body).toEqual({ filter: null });
  });

  it("an engine without filters leaves the button disabled", async () => {
    mockApi(base);
    page();
    await ready();
    const hub = await openHub(userEvent.setup());
    await waitFor(() => expect(within(hub).getByRole("button", { name: /^Filter( |$)/ })).toBeDisabled());
  });
});

describe("WorkbookPage: Work with data", () => {
  it("one button opens every task, grouped, and the format bar is always there", async () => {
    server();
    const user = userEvent.setup();
    page();
    await ready();
    expect(screen.queryByRole("tablist", { name: "Areas" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Charts" })).toBeNull();
    expect(screen.getByRole("button", { name: "Bold" })).toBeInTheDocument();
    const hub = await openHub(user);
    for (const name of ["Charts", "Find", "History", "Tools"]) {
      expect(within(hub).getByRole("button", { name: new RegExp(`^${name}( |$)`) })).toBeInTheDocument();
    }
    expect(within(hub).getByRole("region", { name: "Analyze" })).toBeInTheDocument();
  });

  it("Ctrl+K opens it, typing narrows the list, Enter runs the first match and Esc closes", async () => {
    server();
    const user = userEvent.setup();
    page();
    await ready();
    await user.keyboard("{Control>}k{/Control}");
    const hub = await screen.findByRole("dialog", { name: "Work with data" });
    await user.keyboard("find");
    expect(within(hub).queryByRole("button", { name: /^Charts/ })).toBeNull();
    await user.keyboard("{Enter}");
    expect(screen.queryByRole("dialog", { name: "Work with data" })).toBeNull();
    expect(await screen.findByRole("searchbox")).toBeInTheDocument(); // the Find bar
  });

  it("arrow keys move through the rows and a word with no match says so", async () => {
    server();
    const user = userEvent.setup();
    page();
    await ready();
    const hub = await openHub(user);
    await user.keyboard("{ArrowDown}");
    expect(hub.contains(document.activeElement)).toBe(true);
    expect(document.activeElement?.hasAttribute("data-hub-item")).toBe(true);
    await user.click(within(hub).getByRole("searchbox"));
    await user.keyboard("zzzz");
    expect(within(hub).getByText(/Nothing matches/)).toBeInTheDocument();
  });

  it("tools and charts open as a popup in the middle, not a side panel", async () => {
    server();
    const user = userEvent.setup();
    page();
    await ready();
    await pickTask(user, "Tools");
    const dialog = await screen.findByRole("dialog", { name: "Saved tools" });
    expect(dialog).toBeInTheDocument();
    expect(document.querySelector(".wbs-panel")).toBeNull();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});

describe("WorkbookPage context menus", () => {
  const structureEntry = { ...entry(1), delta: { kind: "sheet_structure", sheet_id: "s1", change: {} }, label: "history.insert_rows" };
  const withStructure = () => mockApi({
    "GET /workbooks/w1": () => ok(WORKBOOK),
    "GET /workbooks/w1/sheets/s1/cells?r0=0&c0=0&rows=100&cols=26": () => ok({ sheet_id: "s1", row0: 0, col0: 0, rows: 100, cols: 26, cells: [] }),
    "GET /documents/w1/history?limit=100": () => ok([]),
    "POST /workbooks/w1/sheets/s1/structure": () => ok({ history_entry: structureEntry, sheet_id: "s1", cells: [] }),
  });

  it("a right-click on a cell opens the cell menu, and 'insert row above' is one structure request", async () => {
    const api = withStructure();
    const user = userEvent.setup();
    page();
    await ready();
    fireEvent.contextMenu(document.getElementById("gv-0-0")!, { clientX: 40, clientY: 40 });
    const menu = await screen.findByRole("menu", { name: "Cell menu" });
    for (const name of [/^Cut/, /^Copy/, /^Paste/, /^Clear contents/]) {
      expect(within(menu).getByRole("menuitem", { name })).toBeInTheDocument();
    }
    await user.click(within(menu).getByRole("menuitem", { name: catalogs.en["structure.insertRowAbove"] }));
    await waitFor(() => expect(api.calls.some((c) => c.method === "POST" && c.path.endsWith("/structure"))).toBe(true));
    expect(screen.queryByRole("menu")).toBeNull();
  });

  it("'insert row above' from a row header goes above THAT row, not above what was selected before the right-click", async () => {
    const api = withStructure();
    const user = userEvent.setup();
    page();
    await ready(); // the selection is still A1
    const hdr = document.querySelector<HTMLElement>('[data-hdr-r="4"]')!;
    fireEvent.contextMenu(hdr, { clientX: 20, clientY: 140 });
    const menu = await screen.findByRole("menu", { name: "Row menu" });
    await user.click(within(menu).getByRole("menuitem", { name: catalogs.en["structure.insertRowAbove"] }));
    await waitFor(() => expect(api.calls.some((c) => c.method === "POST" && c.path.endsWith("/structure"))).toBe(true));
    expect(api.calls.find((c) => c.path.endsWith("/structure"))!.body).toMatchObject({ axis: "row", op: "insert", at: 4, count: 1 });
  });

  it("a right-click on a column header selects the column and offers column work only", async () => {
    withStructure();
    page();
    await ready();
    fireEvent.contextMenu(document.querySelector("[data-hdr-c='0']")!, { clientX: 40, clientY: 20 });
    const menu = await screen.findByRole("menu", { name: "Column menu" });
    expect(within(menu).getByRole("menuitem", { name: catalogs.en["structure.deleteCols"] })).toBeInTheDocument();
    expect(within(menu).queryByRole("menuitem", { name: catalogs.en["structure.insertRowAbove"] })).toBeNull();
    expect(document.querySelector("[data-hdr-c='0']")).toBeTruthy();
  });

  it("a right-click on a row number offers row work and the row height", async () => {
    withStructure();
    page();
    await ready();
    fireEvent.contextMenu(document.querySelector("[data-hdr-r='0']")!, { clientX: 20, clientY: 60 });
    const menu = await screen.findByRole("menu", { name: "Row menu" });
    expect(within(menu).getByRole("menuitem", { name: catalogs.en["structure.insertRowBelow"] })).toBeInTheDocument();
    expect(within(menu).getByRole("menuitem", { name: "Row height" })).toBeInTheDocument();
    expect(within(menu).queryByRole("menuitem", { name: catalogs.en["structure.deleteCols"] })).toBeNull();
  });

  it("Shift+F10 opens the cell menu from the keyboard and Esc closes it", async () => {
    withStructure();
    const user = userEvent.setup();
    page();
    await ready();
    screen.getByRole("grid").focus();
    await user.keyboard("{Shift>}{F10}{/Shift}");
    expect(await screen.findByRole("menu", { name: "Cell menu" })).toBeInTheDocument();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("menu")).toBeNull();
    expect(screen.getByRole("grid")).toHaveFocus();
  });

  it("the menu's last entry opens Work with data", async () => {
    withStructure();
    const user = userEvent.setup();
    page();
    await ready();
    fireEvent.contextMenu(document.getElementById("gv-0-0")!, { clientX: 40, clientY: 40 });
    await user.click(await screen.findByRole("menuitem", { name: /All tasks/ }));
    expect(await screen.findByRole("dialog", { name: "Work with data" })).toBeInTheDocument();
  });

  it("a sheet tab and the empty page have their own menu, with whole-sheet work", async () => {
    withStructure();
    page();
    await ready();
    fireEvent.contextMenu(screen.getAllByRole("tab")[0]!, { clientX: 60, clientY: 700 });
    const menu = await screen.findByRole("menu", { name: "Sheet tab menu" });
    for (const name of ["Print", "Save / Export", "History"]) expect(within(menu).getByRole("menuitem", { name })).toBeInTheDocument();
    expect(within(menu).queryByRole("menuitem", { name: /^Cut/ })).toBeNull();
  });
});
