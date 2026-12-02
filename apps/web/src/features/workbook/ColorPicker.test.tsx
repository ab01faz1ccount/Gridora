import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { usePrefs } from "@/state/prefs";
import { ColorPicker } from "./ColorPicker";

beforeEach(() => usePrefs.setState({ locale: "en" }));

describe("ColorPicker", () => {
  it("shows the colour on a button; nothing is sent until Apply, and Apply sends the typed colour", async () => {
    const onPick = vi.fn();
    render(<ColorPicker label="Fill" initial="#112233" onPick={onPick} />);
    const user = userEvent.setup();
    await user.dblClick(screen.getByRole("button", { name: "Fill" }));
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
    render(<ColorPicker label="Text" initial="#FF0000" onPick={onPick} />);
    const user = userEvent.setup();
    await user.dblClick(screen.getByRole("button", { name: "Text" }));
    const ring = screen.getByRole("slider", { name: "Hue" });
    expect(ring).toHaveAttribute("aria-valuenow", "0");
    fireEvent.keyDown(ring, { key: "ArrowRight", shiftKey: true });
    expect(ring).toHaveAttribute("aria-valuenow", "15");
    await user.click(screen.getByRole("button", { name: "#96BF8A" }));
    expect(onPick).toHaveBeenCalledWith("#96BF8A");
  });

  it("one click applies the last colour chosen; a double click opens the palette, and a chosen colour becomes the square's colour", async () => {
    const onPick = vi.fn();
    render(<ColorPicker label="Fill" initial="#112233" onPick={onPick} />);
    const user = userEvent.setup();
    const btn = screen.getByRole("button", { name: "Fill" });
    await user.click(btn);
    await waitFor(() => expect(onPick).toHaveBeenLastCalledWith("#112233"));
    expect(screen.queryByRole("dialog")).toBeNull();
    await user.dblClick(btn);
    expect(screen.getByRole("dialog", { name: "Fill" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "#96BF8A" }));
    expect(screen.getByRole("button", { name: "Fill" }).firstElementChild).toHaveStyle({ background: "rgb(150, 191, 138)" });
    await user.click(screen.getByRole("button", { name: "Fill" }));
    await waitFor(() => expect(onPick).toHaveBeenLastCalledWith("#96BF8A"));
  });

  it("Cancel closes without sending", async () => {
    const onPick = vi.fn();
    render(<ColorPicker label="Fill" initial="#FFFFFF" onPick={onPick} />);
    const user = userEvent.setup();
    await user.dblClick(screen.getByRole("button", { name: "Fill" }));
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onPick).not.toHaveBeenCalled();
  });
});
