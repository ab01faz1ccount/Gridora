import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Button } from "@/components/Button";
import { Banner } from "@/components/Feedback";
import { DesignPage } from "./DesignPage";

describe("design primitives", () => {
  it("Button maps variant, size and icon to classes", () => {
    render(<Button variant="ghost" size="sm" icon aria-label="x" />);
    const cls = screen.getByRole("button").className;
    expect(cls).toContain("btn-ghost");
    expect(cls).toContain("btn-sm");
    expect(cls).toContain("btn-icon");
  });

  it("errors and warnings are announced as alerts, the rest as status", () => {
    const { rerender } = render(<Banner tone="bad" title="t" />);
    expect(screen.getByRole("alert")).toBeInTheDocument();
    rerender(<Banner tone="ok" title="t" />);
    expect(screen.getByRole("status")).toBeInTheDocument();
  });

  it("the design page renders every section", () => {
    render(<DesignPage />);
    expect(screen.getAllByRole("heading", { level: 2 }).length).toBeGreaterThanOrEqual(8);
  });
});
