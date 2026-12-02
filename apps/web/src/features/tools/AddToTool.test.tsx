import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it } from "vitest";
import { usePrefs } from "@/state/prefs";
import { AddToTool } from "./AddToTool";
import { useToolDraft } from "./toolDraft";

beforeEach(() => {
  usePrefs.setState({ digits: "latin", locale: "en" });
  useToolDraft.setState({ steps: [] });
});

describe("AddToTool", () => {
  it("keeps the step as configured and asks only for the ticked column", async () => {
    const user = userEvent.setup();
    render(<AddToTool type="sort" schemaVersion={1} label="Sort" columns={["month", "sales"]}
      params={{ keys: [{ column: "month", order: "asc" }] }} />);
    await user.click(screen.getByRole("button", { name: "Add to a new tool" }));
    await user.click(screen.getByRole("checkbox", { name: /month/ }));
    await user.click(screen.getByRole("button", { name: "Add step" }));
    const [d] = useToolDraft.getState().steps;
    expect(d?.step.params).toEqual({ keys: [{ column: { $input: "input_1" }, order: "asc" }] });
    expect(d?.inputs).toMatchObject([{ name: "input_1", kind: "column", required: true }]);
  });
});
