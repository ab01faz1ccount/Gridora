import { QueryClient } from "@tanstack/react-query";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api } from "@/api/client";
import { putList } from "./listSaver";

afterEach(() => vi.restoreAllMocks());

describe("putList", () => {
  it("sends the version it was made from and remembers the new one", async () => {
    const qc = new QueryClient();
    qc.setQueryData(["shapes"], { shapes: [], rev: "one" });
    const put = vi.spyOn(api, "put").mockResolvedValue({ rev: "two" });
    await putList(qc, ["shapes"], "/x", "shapes", [1]);
    expect(put).toHaveBeenCalledWith("/x", { shapes: [1], base_rev: "one" });
    expect(qc.getQueryData(["shapes"])).toEqual({ shapes: [1], rev: "two" });
  });
});
