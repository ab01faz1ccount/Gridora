import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { catalogs } from "@/i18n";
import { applyTheme, useTheme } from "@/state/theme";
import { ThemeToggle } from "./ThemeToggle";

describe("ThemeToggle", () => {
  beforeEach(() => {
    useTheme.setState({ theme: "dark" });
    applyTheme("dark");
  });

  it("says what pressing it will do, switches the page theme and remembers it", async () => {
    const user = userEvent.setup();
    render(<ThemeToggle />);
    const btn = screen.getByRole("button", { name: catalogs.fa["theme.toLight"] });
    await user.click(btn);
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(localStorage.getItem("gridora.light")).toBe("1");
    expect(screen.getByRole("button", { name: catalogs.fa["theme.toDark"] })).toHaveAttribute("data-mode", "light");
    await user.click(screen.getByRole("button"));
    expect(document.documentElement.dataset.theme).toBe("dark");
    expect(localStorage.getItem("gridora.light")).toBe("0");
  });
});
