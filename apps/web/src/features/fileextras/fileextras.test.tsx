import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { FileExtrasPanel } from "./FileExtrasPanel";

const extras = { comments: [{ sheet_id: "s1", r: 1, c: 1, author: "Sara", text: "Is this right?", threaded: false }], external_links: ["file:///C:/data/Budget.xlsx"] };
const sheets = [{ id: "s1", name: "Sheet1" }] as never;

describe("the Excel file contents panel", () => {
  it("lists a comment, a link and the macro note, and goes to the cell", async () => {
    const onGo = vi.fn();
    const report = { items: [{ code: "xlsx.vba_project", message: "1 macro part", severity: "warning" }] } as never;
    render(<FileExtrasPanel extras={extras} names={[]} sheets={sheets} report={report} onGo={onGo} onClose={() => undefined} />);
    expect(screen.getByText("Is this right?")).toBeInTheDocument();
    expect(screen.getByText("file:///C:/data/Budget.xlsx")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /رفتن به آنجا|Go there/ }));
    expect(onGo).toHaveBeenCalledWith("s1", 1, 1);
  });
});
