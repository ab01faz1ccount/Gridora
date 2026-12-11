import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "@/api/client";
import type { WorkbookEditor } from "@/grid/editing";
import { PriceDialog } from "./PriceDialog";
import { isUrl } from "./priceApi";

describe("isUrl", () => {
  it("recognises only a web address", () => {
    expect(isUrl("https://shop.example/p/1?x=2")).toBe(true);
    expect(isUrl("  http://a.ir/x ")).toBe(true);
    expect(isUrl("see https://a.ir")).toBe(false);
    expect(isUrl("ftp://a.ir/x")).toBe(false);
    expect(isUrl("12345")).toBe(false);
  });
});

const sheet = { id: "s1" } as never;

describe("PriceDialog", () => {
  it("reads the price, and asks toman or rial when the page does not say", async () => {
    const calls: unknown[] = [];
    const editor = {
      workbookId: "w1",
      writeWrapped: vi.fn(async (_path: string, body: (n: number) => unknown) => {
        const b = body(3) as { unit: string | null };
        calls.push(b);
        if (!b.unit) throw new ApiError({ code: "validation_failed", message: "x", status: 400, details: [{ code: "price.unit_unknown", message: "900000" }] });
        return { result: null };
      }),
    } as unknown as WorkbookEditor;
    const done = vi.fn();
    render(<PriceDialog pending={{ r: 1, c: 1, url: "https://shop.example/p" }} editor={editor} sheet={sheet} onKeepText={() => {}} onDone={done} />);
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "قیمت را بگیر" }));
    await screen.findByText(/900000/);
    await user.click(screen.getByRole("button", { name: "تومان" }));
    await waitFor(() => expect(done).toHaveBeenCalled());
    expect(calls).toMatchObject([{ r: 1, c: 1, unit: null }, { unit: "toman" }]);
  });

  it("can keep the address as text", async () => {
    const keep = vi.fn();
    const done = vi.fn();
    render(<PriceDialog pending={{ r: 0, c: 0, url: "https://a.ir/x" }} editor={{} as WorkbookEditor} sheet={sheet} onKeepText={keep} onDone={done} />);
    await userEvent.setup().click(screen.getByRole("button", { name: "نه، فقط آدرس باشد" }));
    expect(keep).toHaveBeenCalledWith({ r: 0, c: 0, url: "https://a.ir/x" });
    expect(done).toHaveBeenCalled();
  });
});
