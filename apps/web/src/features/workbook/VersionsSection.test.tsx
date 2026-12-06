import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { usePrefs } from "@/state/prefs";
import { useUi } from "@/state/ui";
import { mockApi, ok } from "@/test/mockApi";
import { VersionsSection } from "./VersionsSection";

const MARK = { id: "v1", name: "before cleaning", seq: 3, created_at: "2026-12-05T10:00:00Z", reachable: true };
const GONE = { id: "v2", name: "old", seq: 1, created_at: "2026-12-04T10:00:00Z", reachable: false };

beforeEach(() => {
  usePrefs.setState({ locale: "en", digits: "latin" });
  useUi.setState({ toasts: [] });
});

function show(onRestore = vi.fn().mockResolvedValue(undefined)) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><VersionsSection documentId="d1" onRestore={onRestore} /></QueryClientProvider>);
  return onRestore;
}

describe("named versions", () => {
  it("names the current moment, lists it and goes back to it", async () => {
    let marks = [GONE];
    const api = mockApi({
      "GET /documents/d1/versions": () => ok(marks),
      "POST /documents/d1/versions": () => { marks = [MARK, GONE]; return ok(MARK); },
    });
    const onRestore = show();
    const user = userEvent.setup();
    expect(await screen.findByText("old")).toBeInTheDocument();
    expect(screen.getByText(/no longer in the history/)).toBeInTheDocument();
    const buttons = screen.getAllByRole("button", { name: "Go back to this version" });
    expect(buttons[0]).toBeDisabled();
    await user.type(screen.getByLabelText("Name of this version"), "before cleaning");
    await user.click(screen.getByRole("button", { name: "Name this version" }));
    await waitFor(() => expect(api.calls.some((c) => c.method === "POST" && c.path === "/documents/d1/versions")).toBe(true));
    expect(await screen.findByText("before cleaning")).toBeInTheDocument();
    await user.click(screen.getAllByRole("button", { name: "Go back to this version" })[0]!);
    await waitFor(() => expect(onRestore).toHaveBeenCalledWith("v1"));
  });

  it("forgets a name without touching the history", async () => {
    let marks = [MARK];
    const api = mockApi({
      "GET /documents/d1/versions": () => ok(marks),
      "DELETE /documents/d1/versions/v1": () => { marks = []; return ok({ deleted: true }); },
    });
    show();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Forget the name" }));
    expect(await screen.findByText("No named versions yet.")).toBeInTheDocument();
    expect(api.calls.some((c) => c.method === "DELETE")).toBe(true);
  });
});
