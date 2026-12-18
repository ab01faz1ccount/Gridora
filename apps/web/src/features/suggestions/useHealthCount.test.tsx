import type { SheetMeta } from "@contracts";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import * as panels from "@/api/panels";
import { AUTO_CHECK_SAMPLE_ROWS, useHealthCount } from "./useHealthCount";

const sheet = (rows: number): SheetMeta => ({ id: "s1", name: "S", index: 0, visible: "visible", row_count: rows, col_count: 5, rtl: false });
const wrap = ({ children }: { children: ReactNode }) => (
  <QueryClientProvider client={new QueryClient()}>{children}</QueryClientProvider>
);

describe("the automatic data-health check", () => {
  it("reads only a sample of a big sheet, so it cannot keep the server busy for seconds", async () => {
    const spy = vi.spyOn(panels, "suggest").mockResolvedValue({ suggestions: [] } as never);
    renderHook(() => useHealthCount("w1", sheet(48_001)), { wrapper: wrap });
    await waitFor(() => expect(spy).toHaveBeenCalled());
    const range = (spy.mock.calls[0]![1].source as { range: { r1: number } }).range;
    expect(range.r1).toBe(AUTO_CHECK_SAMPLE_ROWS - 1);
  });

  it("reads a small sheet whole", async () => {
    const spy = vi.spyOn(panels, "suggest").mockResolvedValue({ suggestions: [] } as never);
    renderHook(() => useHealthCount("w1", sheet(40)), { wrapper: wrap });
    await waitFor(() => expect(spy).toHaveBeenCalled());
    expect((spy.mock.calls.at(-1)![1].source as { range: { r1: number } }).range.r1).toBe(39);
  });
});
