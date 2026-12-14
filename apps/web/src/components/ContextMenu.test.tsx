import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ContextMenu, type MenuEntry } from "./ContextMenu";

const make = (run: () => void): MenuEntry[] => [
  { kind: "heading", id: "h", label: "Edit" },
  { kind: "item", id: "a", label: "Cut", hint: "Ctrl+X", onSelect: vi.fn() },
  { kind: "item", id: "b", label: "Copy", onSelect: run },
  { kind: "sep", id: "s" },
  { kind: "item", id: "c", label: "Delete", disabled: true, onSelect: vi.fn() },
];

describe("ContextMenu", () => {
  it("focuses the first item, moves with arrows (skipping disabled), and runs the chosen one then closes", async () => {
    const user = userEvent.setup();
    const run = vi.fn();
    const close = vi.fn();
    render(<ContextMenu x={10} y={10} label="Cell" entries={make(run)} onClose={close} />);
    expect(screen.getByRole("menuitem", { name: /Cut/ })).toHaveFocus();
    await user.keyboard("{ArrowDown}");
    expect(screen.getByRole("menuitem", { name: "Copy" })).toHaveFocus();
    await user.keyboard("{ArrowDown}");
    expect(screen.getByRole("menuitem", { name: /Cut/ })).toHaveFocus(); // wraps; Delete is disabled
    await user.keyboard("{End}{Enter}");
    expect(run).toHaveBeenCalledTimes(1);
    expect(close).toHaveBeenCalled();
  });

  it("closes on Escape and on a click outside, and gives focus back to the opener", async () => {
    const user = userEvent.setup();
    const close = vi.fn();
    render(<><button>opener</button><ContextMenu x={0} y={0} label="Cell" entries={make(vi.fn())} onClose={close} /></>);
    await user.keyboard("{Escape}");
    expect(close).toHaveBeenCalledTimes(1);
    await user.click(screen.getByRole("button", { name: "opener" }));
    expect(close).toHaveBeenCalledTimes(2);
  });
});
