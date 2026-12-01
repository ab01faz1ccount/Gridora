import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { PanelModal } from "./PanelModal";

describe("PanelModal", () => {
  it("is a labelled popup; Escape and a click on the backdrop close it; the second popup sits under the first", async () => {
    const onClose = vi.fn();
    const user = userEvent.setup();
    const { container } = render(
      <PanelModal label="Main" belowLabel="Extra" onClose={onClose} below={<p>more</p>}>
        <button>one</button>
      </PanelModal>,
    );
    expect(screen.getByRole("dialog", { name: "Main" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Extra" })).toHaveTextContent("more");
    expect(screen.getByRole("button", { name: "one" })).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledTimes(1);
    await user.pointer({ keys: "[MouseLeft]", target: container.querySelector(".popup-overlay")! });
    expect(onClose).toHaveBeenCalledTimes(2);
    await user.click(screen.getByRole("button", { name: "one" })); // a click inside does not close
    expect(onClose).toHaveBeenCalledTimes(2);
  });
});
