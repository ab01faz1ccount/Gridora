import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { EmptySheetHint } from "./EmptySheetHint";

describe("the empty sheet hint", () => {
  it("offers ready buttons and calls them", async () => {
    const f = { onType: vi.fn(), onTools: vi.fn(), onImport: vi.fn(), onClose: vi.fn() };
    render(<EmptySheetHint {...f} />);
    const buttons = screen.getAllByRole("button");
    expect(buttons).toHaveLength(4);
    await userEvent.click(buttons[0]!);
    await userEvent.click(buttons[1]!);
    expect(f.onType).toHaveBeenCalled();
    expect(f.onTools).toHaveBeenCalled();
  });
});
