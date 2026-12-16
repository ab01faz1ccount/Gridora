import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { SheetMeta } from "@contracts";
import type { WorkbookEditor } from "@/grid/editing";
import { ApiError } from "@/api/client";
import { usePrefs } from "@/state/prefs";
import { useUi } from "@/state/ui";
import { SheetTabs } from "./SheetTabs";

const S = (id: string, name: string, visible: "visible" | "hidden" = "visible", index = 0): SheetMeta =>
  ({ id, name, index, visible, row_count: 3, col_count: 2, rtl: false }) as SheetMeta;
const SHEETS = [S("a", "Sales", "visible", 0), S("b", "Costs", "visible", 1), S("c", "Old", "hidden", 2)];

function setup(sheets = SHEETS, write = vi.fn().mockResolvedValue({ sheet_id: "new" })) {
  const editor = { workbookId: "w", writeResult: write } as unknown as WorkbookEditor;
  const onSelect = vi.fn();
  render(<SheetTabs sheets={sheets} activeId="a" editor={editor} onSelect={onSelect} />);
  return { write, onSelect };
}
const body = (write: ReturnType<typeof vi.fn>) => (write.mock.calls[0]![1] as (n: number) => unknown)(7);
const rightClick = (name: string) => fireEvent.contextMenu(screen.getByRole("tab", { name }), { clientX: 20, clientY: 20 });

describe("SheetTabs", () => {
  beforeEach(() => { usePrefs.setState({ locale: "en" }); useUi.setState({ toasts: [] }); });

  it("shows only visible sheets and adds a sheet with a free name, then switches to it", async () => {
    const { write, onSelect } = setup();
    expect(screen.getAllByRole("tab").map((x) => x.textContent)).toEqual(["Sales", "Costs"]);
    fireEvent.click(screen.getByRole("button", { name: "Add sheet" }));
    await waitFor(() => expect(onSelect).toHaveBeenCalledWith("new"));
    expect(write.mock.calls[0]![0]).toBe("/workbooks/w/sheet-ops");
    expect(body(write)).toEqual({ base_seq: 7, op: "add", name: "Sheet 4" });
  });

  it("renames through a dialog and refuses a bad name", async () => {
    const { write } = setup();
    rightClick("Costs");
    fireEvent.click(screen.getByRole("menuitem", { name: "Rename…" }));
    const box = screen.getByRole("textbox", { name: "Sheet name" });
    expect(box).toHaveValue("Costs");
    fireEvent.change(box, { target: { value: "a/b" } });
    expect(screen.getByRole("button", { name: "Rename" })).toBeDisabled();
    fireEvent.change(box, { target: { value: "Spending" } });
    fireEvent.keyDown(box, { key: "Enter" });
    await waitFor(() => expect(write).toHaveBeenCalled());
    expect(body(write)).toEqual({ base_seq: 7, op: "rename", sheet_id: "b", name: "Spending" });
  });

  it("copies a sheet under a free name and switches to the copy", async () => {
    const { write, onSelect } = setup();
    rightClick("Sales");
    fireEvent.click(screen.getByRole("menuitem", { name: "Copy sheet…" }));
    const box = screen.getByRole("textbox", { name: "Sheet name" });
    expect(box).toHaveValue("Sales (2)");
    fireEvent.click(screen.getByRole("button", { name: "Make the copy" }));
    await waitFor(() => expect(onSelect).toHaveBeenCalledWith("new"));
    expect(body(write)).toEqual({ base_seq: 7, op: "copy", sheet_id: "a", name: "Sales (2)" });
  });

  it("moves, hides, and asks before deleting", async () => {
    const { write } = setup();
    rightClick("Sales");
    expect(screen.getByRole("menuitem", { name: "Move earlier" })).toBeDisabled();
    fireEvent.click(screen.getByRole("menuitem", { name: "Move later" }));
    await waitFor(() => expect(write).toHaveBeenCalledTimes(1));
    expect(body(write)).toEqual({ base_seq: 7, op: "move", sheet_id: "a", to: 1 });

    rightClick("Costs");
    fireEvent.click(screen.getByRole("menuitem", { name: "Delete sheet…" }));
    expect(screen.getByText(/will be deleted/)).toBeInTheDocument();
    expect(write).toHaveBeenCalledTimes(1); // nothing is sent before the confirmation
    fireEvent.click(screen.getByRole("button", { name: "Delete sheet" }));
    await waitFor(() => expect(write).toHaveBeenCalledTimes(2));
    expect((write.mock.calls[1]![1] as (n: number) => unknown)(7)).toEqual({ base_seq: 7, op: "delete", sheet_id: "b" });
  });

  it("lists hidden sheets in the menu and shows one", async () => {
    const { write, onSelect } = setup();
    rightClick("Sales");
    fireEvent.click(screen.getByRole("menuitem", { name: "Show “Old”" }));
    await waitFor(() => expect(onSelect).toHaveBeenCalledWith("c"));
    expect(body(write)).toEqual({ base_seq: 7, op: "visible", sheet_id: "c", visible: "visible" });
  });

  it("does not offer to hide or delete the only sheet", () => {
    setup([S("a", "Only")]);
    rightClick("Only");
    expect(screen.getByRole("menuitem", { name: "Hide sheet" })).toBeDisabled();
    expect(screen.getByRole("menuitem", { name: "Delete sheet…" })).toBeDisabled();
  });

  it("explains a refusal in plain words", async () => {
    const write = vi.fn().mockRejectedValue(new ApiError({ status: 409, code: "operation_conflict", message: "x", details: [{ code: "sheet.defined_name", message: "m" }] }));
    setup(SHEETS, write);
    rightClick("Sales");
    fireEvent.click(screen.getByRole("menuitem", { name: "Hide sheet" }));
    await waitFor(() => expect(useUi.getState().toasts.length).toBe(1));
    expect(useUi.getState().toasts[0]!.text).toMatch(/points at this sheet by name/);
  });
});
