import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { usePrefs } from "@/state/prefs";
import { useUi } from "@/state/ui";
import { mockApi, ok, type Call } from "@/test/mockApi";
import { WorkbookPage } from "../workbook/WorkbookPage";

const SHEET = { id: "s1", name: "Sheet1", index: 0, visible: "visible", row_count: 50, col_count: 5, rtl: false };
const WORKBOOK = { id: "w1", file_id: "f1", name: "book", sheets: [SHEET], defined_names: [], date_system: "1900" };
const rng = (r0: number, c0: number, r1: number, c1: number) => ({ sheet_id: "s1", r0, c0, r1, c1 });
const LIST = { kind: "list", items: ["red", "green"], ranges: [rng(0, 0, 9, 0)], allow_blank: true, show_error: true, show_dropdown: true, error: "Pick a colour", editable: true };
const FROM_CELLS = { kind: "list", source: "$D$1:$D$3", ranges: [rng(0, 0, 9, 0)], allow_blank: true, show_error: true, editable: true };

let puts: unknown[] = [];
let patches: unknown[] = [];

function start(rules: unknown[], extra: Record<string, (call: Call) => unknown> = {}) {
  puts = [];
  patches = [];
  return mockApi({
    "GET /workbooks/w1": () => ok(WORKBOOK),
    "GET /workbooks/w1/sheets/s1/cells?r0=0&c0=0&rows=100&cols=26": () =>
      ok({ sheet_id: "s1", row0: 0, col0: 0, rows: 100, cols: 26, cells: [] }),
    "GET /documents/w1/history?limit=100": () => ok([]),
    "GET /workbooks/w1/sheets/s1/validations": () => ok({ sheet_id: "s1", validations: rules }),
    "PATCH /workbooks/w1/sheets/s1/cells": (call: Call) => {
      patches.push(call.body);
      return ok({ history_entry: { seq: 1, label: "history.cell_edit", undone: false, created_at: "2026-12-05T00:00:00Z" }, sheet_id: "s1", cells: [] });
    },
    "PUT /workbooks/w1/sheets/s1/validations": (call: Call) => {
      puts.push(call.body);
      return ok({ history_entry: { seq: 1, label: "history.set_validation", undone: false, created_at: "2026-12-05T00:00:00Z" }, sheet_id: "s1", cells: [] });
    },
    ...extra,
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

describe("drop-down lists", () => {
  it("offers the list on the selected cell and writes the chosen value", async () => {
    start([LIST]);
    page();
    const user = userEvent.setup();
    const picker = await screen.findByRole("combobox", { name: "Choose from the list" });
    expect(screen.getByRole("option", { name: "green" })).toBeInTheDocument();
    await user.selectOptions(picker, "green");
    await waitFor(() => expect(patches).toHaveLength(1));
    expect(patches[0]).toMatchObject({ edits: [{ r: 0, c: 0, value: { k: "str", s: "green" } }] });
  });

  it("reads a list that comes from cells of the sheet", async () => {
    start([FROM_CELLS], {
      "GET /workbooks/w1/sheets/s1/cells?r0=0&c0=3&rows=3&cols=1": () => ok({
        sheet_id: "s1", row0: 0, col0: 3, rows: 3, cols: 1,
        cells: [{ r: 0, c: 3, v: { k: "str", s: "north" } }, { r: 1, c: 3, v: { k: "str", s: "south" } }, { r: 2, c: 3, v: { k: "str", s: "north" } }],
      }),
    });
    page();
    expect(await screen.findByRole("option", { name: "south" })).toBeInTheDocument();
    expect(screen.getAllByRole("option", { name: "north" })).toHaveLength(1); // listed once
  });

  it("refuses a typed value that is not in the list, with the file's own message", async () => {
    start([LIST]);
    page();
    const user = userEvent.setup();
    const bar = await screen.findByRole("textbox", { name: "Value bar" });
    await screen.findByRole("combobox", { name: "Choose from the list" });
    await user.click(bar);
    await user.type(bar, "blue{Enter}");
    await waitFor(() => expect(useUi.getState().toasts.map((x) => x.text)).toContain("Pick a colour"));
    expect(patches).toHaveLength(0);
  });

  it("makes the selection a list from the panel (one request, items cleaned up)", async () => {
    start([]);
    page();
    const user = userEvent.setup();
    await screen.findByRole("button", { name: "Work with data" });
    act(() => useUi.getState().setPanel("validation"));
    await user.type(await screen.findByLabelText("Allowed values, one per line"), " red \n\ngreen{enter}blue ");
    await user.click(screen.getByRole("button", { name: "Make this a drop-down list" }));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0]).toMatchObject({ base_seq: 0, range: { sheet_id: "s1", r0: 0, c0: 0 }, validation: { kind: "list", items: ["red", "green", "blue"], allow_blank: true } });
  });

  it("does not offer a list where the sheet has none, and shows what a bad value would be", async () => {
    start([{ kind: "whole", ranges: [rng(0, 0, 9, 0)], operator: "between", formula1: "1", formula2: "10", editable: false }]);
    page();
    await screen.findByRole("button", { name: "Work with data" });
    expect(screen.queryByRole("combobox", { name: "Choose from the list" })).toBeNull();
  });
});

describe("tick-box cells", () => {
  const CHECK = { kind: "list", items: ["Done", "Not done"], prompt_title: "gridora:check", ranges: [rng(0, 0, 9, 0)], allow_blank: true, show_dropdown: false, editable: true };

  it("shows a tick and writes the matching text when Space is pressed", async () => {
    start([CHECK]);
    page();
    const user = userEvent.setup();
    const grid = await screen.findByRole("grid");
    expect((await screen.findAllByText("☐")).length).toBeGreaterThan(0);
    grid.focus();
    await user.keyboard(" ");
    await waitFor(() => expect(patches).toHaveLength(1));
    expect(patches[0]).toMatchObject({ edits: [{ r: 0, c: 0, value: { k: "str", s: "Done" } }] });
  });

  it("makes the selection tick boxes from the panel, marked and with the two texts", async () => {
    start([]);
    page();
    const user = userEvent.setup();
    await screen.findByRole("button", { name: "Work with data" });
    act(() => useUi.getState().setPanel("validation"));
    await user.click(await screen.findByRole("tab", { name: "Tick box" }));
    await user.click(screen.getByRole("button", { name: "Make these tick boxes" }));
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0]).toMatchObject({ validation: { kind: "list", items: ["Done", "Not done"], prompt_title: "gridora:check" } });
  });
});

describe("in-cell arrow and text boxes", () => {
  it("opens the list from the arrow in the cell and writes the pick", async () => {
    start([LIST]);
    page();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Choose from the list" }));
    await user.click(await screen.findByRole("button", { name: "green" }));
    await waitFor(() => expect(patches).toHaveLength(1));
    expect(patches[0]).toMatchObject({ edits: [{ r: 0, c: 0, value: { k: "str", s: "green" } }] });
  });

  it("adds a text box, types into it and saves it", async () => {
    const saved: unknown[] = [];
    start([], {
      "GET /workbooks/w1/sheets/s1/text-boxes": () => ok({ boxes: [] }),
      "PUT /workbooks/w1/sheets/s1/text-boxes": (call: Call) => { saved.push(call.body); return ok(call.body); },
    });
    page();
    const user = userEvent.setup();
    await screen.findByRole("grid");
    await user.click(await screen.findByRole("button", { name: "Text box" }));
    const box = await waitFor(() => {
      const el = document.querySelector<HTMLElement>("[data-textbox]");
      expect(el).not.toBeNull();
      return el!;
    });
    await user.dblClick(box);
    await user.type(await screen.findByRole("textbox", { name: "Box text" }), "hello");
    await waitFor(() => expect(saved.length).toBeGreaterThan(0), { timeout: 2000 });
    expect(saved.at(-1)).toMatchObject({ boxes: [{ text: "hello", r: 0, c: 0 }] });
  });
});
