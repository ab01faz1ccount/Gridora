import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { usePrefs } from "@/state/prefs";
import { mockApi, ok } from "@/test/mockApi";
import { criterionFor, FilterMenu, sortEntries, type FilterEntry } from "./FilterMenu";

const E = (key: string, label: string, selected = true): FilterEntry => ({ key, label, kind: "text", count: 1, selected });
const ENTRIES = [E("t:shiraz", "Shiraz", false), E("t:tehran", "Tehran"), E("b", "", false)];
const anchor = { left: 10, bottom: 20 } as DOMRect;

describe("criterionFor", () => {
  it("everything ticked means no filter on the column", () => {
    expect(criterionFor(ENTRIES, new Set(ENTRIES.map((e) => e.key)), false)).toBeNull();
  });
  it("otherwise lists the ticked values; a cut-off list never counts as everything", () => {
    expect(criterionFor(ENTRIES, new Set(["t:tehran"]), false)).toEqual({ keys: [["t:tehran", "Tehran"]], exclude: false });
    expect(criterionFor(ENTRIES, new Set(ENTRIES.map((e) => e.key)), true)?.keys).toHaveLength(3);
  });
});

describe("FilterMenu", () => {
  beforeEach(() => usePrefs.setState({ locale: "en" }));
  it("lists the values with the current choice ticked, and applies the new choice", async () => {
    const api = mockApi({
      "GET /workbooks/w/sheets/s/filter/values?col=0&q=": () => ok({ entries: ENTRIES, total: 3, truncated: false }),
    });
    const onApply = vi.fn();
    render(<FilterMenu workbookId="w" sheetId="s" col={0} anchor={anchor} filtered onApply={onApply} onClose={() => undefined} />);
    await waitFor(() => expect(screen.getByRole("checkbox", { name: /Tehran/ })).toBeChecked());
    expect(screen.getByRole("checkbox", { name: /Shiraz/ })).not.toBeChecked();
    expect(screen.getByRole("checkbox", { name: /Blanks/ })).not.toBeChecked();
    await userEvent.setup().click(screen.getByRole("checkbox", { name: /Shiraz/ }));
    fireEvent.click(screen.getByRole("button", { name: "OK" }));
    expect(onApply).toHaveBeenCalledWith({ keys: [["t:shiraz", "Shiraz"], ["t:tehran", "Tehran"]], exclude: false });
    fireEvent.click(screen.getByRole("button", { name: "Clear filter from this column" }));
    expect(onApply).toHaveBeenLastCalledWith(null);
    expect(api.calls[0]!.path).toContain("col=0");
  });

  it("Select all ticks everything, and Escape closes", async () => {
    mockApi({ "GET /workbooks/w/sheets/s/filter/values?col=0&q=": () => ok({ entries: ENTRIES, total: 3, truncated: false }) });
    const onApply = vi.fn();
    const onClose = vi.fn();
    render(<FilterMenu workbookId="w" sheetId="s" col={0} anchor={anchor} filtered={false} onApply={onApply} onClose={onClose} />);
    await waitFor(() => screen.getByRole("checkbox", { name: "Select all" }));
    await userEvent.setup().click(screen.getByRole("checkbox", { name: "Select all" }));
    fireEvent.click(screen.getByRole("button", { name: "OK" }));
    expect(onApply).toHaveBeenCalledWith(null);
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).toHaveBeenCalled();
  });
});

describe("sortEntries", () => {
  it("orders numbers naturally and puts blanks last", () => {
    const e = ["10", "2", "100", "1"].map((l) => ({ key: l, label: l }));
    e.push({ key: "b", label: "" });
    expect(sortEntries(e).map((x) => x.label)).toEqual(["1", "2", "10", "100", ""]);
    const fa = ["۱۰", "۲", "۱"].map((l) => ({ key: l, label: l }));
    expect(sortEntries(fa).map((x) => x.label)).toEqual(["۱", "۲", "۱۰"]);
  });
});
