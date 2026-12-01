import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { usePrefs } from "@/state/prefs";
import { ColorPicker } from "./ColorPicker";

beforeEach(() => usePrefs.setState({ locale: "en" }));

describe("ColorPicker", () => {
  it("shows the colour on a button; nothing is sent until Apply, and Apply sends the typed colour", async () => {
    const onPick = vi.fn();
    render(<ColorPicker label="Fill" value="#112233" onPick={onPick} />);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Fill" }));
    const pop = screen.getByRole("dialog", { name: "Fill" });
    const hex = within(pop).getByLabelText("Hex code");
    expect(hex).toHaveValue("#112233");
    await user.clear(hex);
    await user.type(hex, "c7ff2e");
    expect(onPick).not.toHaveBeenCalled();
    await user.click(within(pop).getByRole("button", { name: "Apply" }));
    expect(onPick).toHaveBeenCalledWith("#C7FF2E");
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("a swatch picks at once; the hue ring answers the arrow keys", async () => {
    const onPick = vi.fn();
    render(<ColorPicker label="Text" value="#FF0000" onPick={onPick} />);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Text" }));
    const ring = screen.getByRole("slider", { name: "Hue" });
    expect(ring).toHaveAttribute("aria-valuenow", "0");
    fireEvent.keyDown(ring, { key: "ArrowRight", shiftKey: true });
    expect(ring).toHaveAttribute("aria-valuenow", "15");
    await user.click(screen.getByRole("button", { name: "#96BF8A" }));
    expect(onPick).toHaveBeenCalledWith("#96BF8A");
  });

  it("Cancel closes without sending", async () => {
    const onPick = vi.fn();
    render(<ColorPicker label="Fill" value="#FFFFFF" onPick={onPick} />);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Fill" }));
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onPick).not.toHaveBeenCalled();
  });
});
