import { describe, expect, it, vi } from "vitest";
import { api } from "./client";
import { exportTable } from "./panels";

describe("exportTable", () => {
  it("names the format: the server requires it (an empty body was rejected as invalid)", async () => {
    const post = vi.spyOn(api, "post").mockResolvedValue({} as never);
    await exportTable("t1");
    expect(post).toHaveBeenCalledWith("/tables/t1/export", { format: "csv" });
  });
});
