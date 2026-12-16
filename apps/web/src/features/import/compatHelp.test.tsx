import type { CompatibilityReport } from "@contracts";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { usePrefs } from "@/state/prefs";
import { useUi } from "@/state/ui";
import { CompatPanel } from "./CompatPanel";
import { COMPAT_HELP, leadingCount } from "./compatHelp";

const item = (code: string, message: string, status: "supported" | "partial" | "unsupported", preserved: boolean) =>
  ({ code, message, status, preserved, editable: !preserved });
const REPORT: CompatibilityReport = {
  source: "import", generated_at: "2026-12-13T10:00:00Z",
  items: [
    item("xlsx.pivot_table", "2 pivot table part(s) are kept but not shown", "unsupported", true),
    item("xlsx.merged_cells", "3 merged range(s) are shown", "supported", false),
    item("xlsx.something_new", "engine words", "partial", false),
  ],
  summary: { supported: 1, partial: 1, unsupported: 1 },
};

beforeEach(() => { usePrefs.setState({ digits: "latin", locale: "en" }); useUi.setState({ panel: "report", opSeed: null }); });

describe("what the file contains, explained", () => {
  it("explains each part in plain words, with its count, and keeps the engine's text under it", () => {
    render(<CompatPanel report={REPORT} onClose={() => undefined} />);
    expect(screen.getByText(/The Excel pivot table is outlined on the sheet/)).toBeInTheDocument();
    expect(screen.getByText(/Merged cells are drawn in the grid/)).toBeInTheDocument();
    expect(screen.getByText("2 ×")).toBeInTheDocument();
    expect(screen.getByText("2 pivot table part(s) are kept but not shown")).toBeInTheDocument();
    expect(screen.getByText("engine words")).toBeInTheDocument(); // a code without help shows the engine's message alone
  });
  it("offers the way to work with it: a new pivot table, or Data health for the merges", async () => {
    const user = userEvent.setup();
    render(<CompatPanel report={REPORT} onClose={() => undefined} />);
    await user.click(screen.getByRole("button", { name: "Build a new pivot table" }));
    expect(useUi.getState().panel).toBe("operations");
    expect(useUi.getState().opSeed?.type).toBe("pivot");
    await user.click(screen.getByRole("button", { name: "Open Data health" }));
    expect(useUi.getState().panel).toBe("health");
  });
  it("reads the count at the start of a message", () => {
    expect(leadingCount("12 merged range(s)")).toBe(12);
    expect(leadingCount("Macros (VBA) are kept")).toBeNull();
    expect(Object.keys(COMPAT_HELP).every((c) => c.includes("."))).toBe(true);
  });
});
