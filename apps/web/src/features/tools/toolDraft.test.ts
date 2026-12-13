import { describe, expect, it } from "vitest";
import { draftInputs, leafLabel, leafValue, leaves, makeStep, runValue } from "./toolDraft";

const params = { keys: [{ column: "شهر", order: "asc" }], has_header: true, limit: 5 };

describe("tool draft", () => {
  it("lists the values of a step and tells columns from plain values", () => {
    const l = leaves(params, ["شهر", "فروش"]);
    expect(l.find((x) => x.value === "شهر")).toMatchObject({ kind: "column", path: ["keys", 0, "column"] });
    expect(l.find((x) => x.value === "asc")?.kind).toBe("value");
    expect(l.map((x) => x.path.join("/"))).toEqual(["keys/0/column", "keys/0/order", "has_header", "limit"]);
  });

  it("replaces asked values by placeholders and declares the inputs", () => {
    const d = makeStep("sort", 1, "sort", params, [
      { path: ["keys", 0, "column"], kind: "column", label: "ستون مرتب‌سازی" },
      { path: ["limit"], kind: "value", label: "" },
    ], new Set());
    expect(d.step.params).toEqual({ keys: [{ column: { $input: "input_1" }, order: "asc" }], has_header: true, limit: { $input: "input_2" } });
    expect(d.inputs).toEqual([
      { name: "input_1", kind: "column", label: "ستون مرتب‌سازی", required: true },
      { name: "input_2", kind: "value", label: "input_2", required: true },
    ]);
    expect(params.keys[0]?.column).toBe("شهر"); // the original is untouched
  });

  it("never reuses an input name already taken by an earlier step", () => {
    const first = makeStep("sort", 1, "a", params, [{ path: ["limit"], kind: "value", label: "n" }], new Set());
    const second = makeStep("sort", 1, "b", params, [{ path: ["limit"], kind: "value", label: "n" }], new Set(draftInputs([first]).map((i) => i.name)));
    expect(second.inputs[0]?.name).not.toBe(first.inputs[0]?.name);
  });

  it("turns run-form text into numbers and booleans only when it clearly is one", () => {
    expect(runValue(" 12 ")).toBe(12);
    expect(runValue("3.5")).toBe(3.5);
    expect(runValue("007")).toBe("007");
    expect(runValue("true")).toBe(true);
    expect(runValue("تهران")).toBe("تهران");
  });
});

describe("plain names for the values of a step", () => {
  const catalog = {
    "ops.sort.params.has_header.title": "ردیف اول عنوان ستون‌هاست",
    "ops.sort.params.keys.items.column.title": "ستون",
    "ops.filter.params.where.op.title": "نوع مقایسه",
    "ops.filter.params.where.op.options.gt": "بزرگ‌تر از",
  };
  it("uses the catalog title, then any operation's title for the same name, then the name itself", () => {
    expect(leafLabel(catalog, "sort", ["has_header"])).toBe("ردیف اول عنوان ستون‌هاست");
    expect(leafLabel(catalog, "filter", ["where", "op"])).toBe("نوع مقایسه");
    expect(leafLabel(catalog, "other", ["has_header"])).toBe("ردیف اول عنوان ستون‌هاست");
    expect(leafLabel({}, "x", ["keys", 0, "sort_order"])).toBe("sort order");
  });
  it("says yes or no for switches and the option's label for choices", () => {
    const words = { yes: "بله", no: "خیر" };
    expect(leafValue(catalog, "sort", ["has_header"], true, words)).toBe("بله");
    expect(leafValue(catalog, "filter", ["where", "op"], "gt", words)).toBe("بزرگ‌تر از");
    expect(leafValue(catalog, "filter", ["where", "op"], "zz", words)).toBe("zz");
  });
});
