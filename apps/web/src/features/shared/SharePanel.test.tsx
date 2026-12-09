import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { usePrefs } from "@/state/prefs";
import { useUi } from "@/state/ui";
import { mockApi, ok, type Call } from "@/test/mockApi";
import { SharePanel } from "./SharePanel";

let live: unknown[] = [];
let posts: unknown[] = [];
let stops: string[] = [];

beforeEach(() => {
  live = [{ id: "L1", created_at: "2026-12-01T10:00:00Z", expires_at: null }];
  posts = [];
  stops = [];
  usePrefs.setState({ digits: "latin", locale: "en" });
  useUi.setState({ toasts: [] });
  mockApi({
    "GET /workbooks/w1/shares": () => ok(live),
    "POST /workbooks/w1/shares": (call: Call) => {
      posts.push(call.body);
      return { status: 201, body: { data: { id: "L2", created_at: "2026-12-08T10:00:00Z", expires_at: null, token: "SECRET-TOKEN-VALUE", path: "/s/SECRET-TOKEN-VALUE" } } };
    },
    "DELETE /workbooks/w1/shares/L1": (call: Call) => {
      stops.push(call.path);
      live = [];
      return ok(null);
    },
  });
});

function show() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={qc}><SharePanel workbookId="w1" onClose={() => undefined} /></QueryClientProvider>);
}

describe("share panel", () => {
  it("makes a link with the chosen expiry and shows the address once", async () => {
    show();
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText("The link works for"), "30");
    await user.click(screen.getByRole("button", { name: "Make a link" }));
    const box = await screen.findByLabelText("Share link");
    expect(box).toHaveValue(`${window.location.origin}/s/SECRET-TOKEN-VALUE`);
    expect(box).toHaveAttribute("readonly");
    expect(posts).toEqual([{ expires_in_days: 30 }]);
    expect(screen.getByText(/cannot be shown again/)).toBeInTheDocument();
  });

  it("lists live links without any secret, and stops one", async () => {
    show();
    const user = userEvent.setup();
    expect(await screen.findByText("until stopped")).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("SECRET");
    await user.click(screen.getByRole("button", { name: "Stop this link" }));
    await waitFor(() => expect(stops).toHaveLength(1));
    expect(await screen.findByText("No links yet.")).toBeInTheDocument();
  });

  it("copying puts the address on the clipboard", async () => {
    show();
    const user = userEvent.setup();   // user-event installs its own clipboard; spy on that one
    const write = vi.spyOn(navigator.clipboard, "writeText");
    await user.click(await screen.findByRole("button", { name: "Make a link" }));
    await screen.findByLabelText("Share link");
    await user.click(screen.getByRole("button", { name: "Copy the link" }));
    expect(write).toHaveBeenCalledWith(`${window.location.origin}/s/SECRET-TOKEN-VALUE`);
  });
});
