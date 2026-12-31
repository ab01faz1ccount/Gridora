import { QueryClient } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { putList, type ListEditor } from "./listSaver";

describe("putList", () => {
  it("names the version and history head it was made from and remembers the new version", async () => {
    const qc = new QueryClient();
    qc.setQueryData(["shapes"], { shapes: [1], rev: "one" });
    const sent = vi.fn();
    const editor: ListEditor = {
      saveList: async (path, body, done) => {
        sent(path, body(7));
        done({ rev: "two" } as never);
      },
    };
    await putList(editor, qc, ["shapes"], "/x", "shapes", [1]);
    expect(sent).toHaveBeenCalledWith("/x", { shapes: [1], base_rev: "one", base_seq: 7 });
    expect(qc.getQueryData(["shapes"])).toEqual({ shapes: [1], rev: "two" });
  });
});
