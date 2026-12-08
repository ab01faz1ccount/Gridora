import { describe, expect, it } from "vitest";
import { asciiDigits, buildRule, coversCell, describe as say, emptyForm, lookCss, plain, quantize, validForm } from "./rules";

const R = { r0: 0, c0: 1, r1: 9, c1: 1 };

describe("colour rule form", () => {
  it("needs a value (two for between) except for duplicate and unique", () => {
    expect(validForm(emptyForm)).toBe(false);
    expect(validForm({ ...emptyForm, v1: "5" })).toBe(true);
    expect(validForm({ ...emptyForm, kind: "between", v1: "5" })).toBe(false);
    expect(validForm({ ...emptyForm, kind: "between", v1: "5", v2: "9" })).toBe(true);
    expect(validForm({ ...emptyForm, kind: "duplicate" })).toBe(true);
    expect(validForm({ ...emptyForm, kind: "unique" })).toBe(true);
  });

  it("builds a cellIs rule with the chosen look; Persian digits become numbers", () => {
    const rule = buildRule({ ...emptyForm, kind: "between", v1: "۵", v2: "۹٫۵", preset: "green", bold: true }, R, "s1");
    expect(rule).toMatchObject({
      kind: "cellIs", operator: "between", formula1: "5", formula2: "9.5", fill_color: "#C6EFCE", font_color: "#006100", bold: true,
      ranges: [{ sheet_id: "s1", ...R }],
    });
  });

  it("builds text, duplicate and unique rules; a font-only look has no fill", () => {
    expect(buildRule({ ...emptyForm, kind: "contains", v1: " ab " }, R, "s1")).toMatchObject({ kind: "containsText", text: "ab" });
    expect(buildRule({ ...emptyForm, kind: "duplicate" }, R, "s1").kind).toBe("duplicateValues");
    expect(buildRule({ ...emptyForm, kind: "unique", preset: "redText" }, R, "s1")).toMatchObject({ kind: "uniqueValues", fill_color: null, font_color: "#C00000" });
  });

  it("converts digits and reads rules back in plain words", () => {
    expect(asciiDigits("٣٫٥ ۱۲")).toBe("3.5 12");
    expect(plain('"a""b"')).toBe('a"b');
    expect(say({ ranges: [], kind: "cellIs", operator: "between", formula1: "5", formula2: '"x"' })).toEqual({
      key: "condformat.d.between", values: { a: "5", b: "x" },
    });
    expect(say({ ranges: [], kind: "other" }).key).toBe("condformat.d.other");
  });

  it("turns a look into css, and rounds the window outwards", () => {
    expect(lookCss({ fill_color: "#FFFF00", font_color: null, bold: true })).toEqual({ backgroundColor: "#FFFF00", fontWeight: 700 });
    expect(quantize({ r0: 61, r1: 95, c0: 3, c1: 9 })).toEqual({ r0: 50, c0: 0, rows: 50, cols: 16 });
    expect(coversCell({ ranges: [{ sheet_id: "s", ...R }], kind: "other" }, 5, 1)).toBe(true);
    expect(coversCell({ ranges: [{ sheet_id: "s", ...R }], kind: "other" }, 5, 2)).toBe(false);
  });
});
