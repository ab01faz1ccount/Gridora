import { describe, expect, it } from "vitest";
import { addRange, allBounds, boundsOf, covers, deselect, fillByKey, fillTarget, inAny, inRange, navigate, single, type Dims, type Selection } from "./selection";

const ltr: Dims = { rowCount: 100, colCount: 10, pageRows: 20, rtl: false };
const rtl: Dims = { ...ltr, rtl: true };
const at = (r: number, c: number) => single({ r, c });

describe("navigation (LTR sheet)", () => {
  it("arrows move one cell and clamp at the edges", () => {
    expect(navigate(at(5, 5), { key: "ArrowRight" }, ltr)?.active).toEqual({ r: 5, c: 6 });
    expect(navigate(at(5, 5), { key: "ArrowLeft" }, ltr)?.active).toEqual({ r: 5, c: 4 });
    expect(navigate(at(0, 0), { key: "ArrowUp" }, ltr)?.active).toEqual({ r: 0, c: 0 });
    expect(navigate(at(0, 0), { key: "ArrowLeft" }, ltr)?.active).toEqual({ r: 0, c: 0 });
    expect(navigate(at(99, 9), { key: "ArrowDown" }, ltr)?.active).toEqual({ r: 99, c: 9 });
    expect(navigate(at(99, 9), { key: "ArrowRight" }, ltr)?.active).toEqual({ r: 99, c: 9 });
  });
});

describe("navigation (RTL sheet): arrow keys follow what the user SEES", () => {
  it("ArrowLeft goes to the next column, ArrowRight to the previous one", () => {
    expect(navigate(at(5, 5), { key: "ArrowLeft" }, rtl)?.active).toEqual({ r: 5, c: 6 });
    expect(navigate(at(5, 5), { key: "ArrowRight" }, rtl)?.active).toEqual({ r: 5, c: 4 });
  });
  it("up/down are unchanged", () => {
    expect(navigate(at(5, 5), { key: "ArrowDown" }, rtl)?.active).toEqual({ r: 6, c: 5 });
  });
  it("Tab follows reading order in both directions (next column)", () => {
    expect(navigate(at(5, 5), { key: "Tab" }, rtl)?.active).toEqual({ r: 5, c: 6 });
    expect(navigate(at(5, 5), { key: "Tab", shift: true }, rtl)?.active).toEqual({ r: 5, c: 4 });
    expect(navigate(at(5, 5), { key: "Tab" }, ltr)?.active).toEqual({ r: 5, c: 6 });
  });
  it("Home goes to column A (the right-most column of an RTL sheet)", () => {
    expect(navigate(at(5, 5), { key: "Home" }, rtl)?.active).toEqual({ r: 5, c: 0 });
  });
});

describe("other keys", () => {
  it("page, home/end, ctrl+home/end", () => {
    expect(navigate(at(50, 3), { key: "PageDown" }, ltr)?.active).toEqual({ r: 70, c: 3 });
    expect(navigate(at(5, 3), { key: "PageUp" }, ltr)?.active).toEqual({ r: 0, c: 3 });
    expect(navigate(at(50, 3), { key: "End" }, ltr)?.active).toEqual({ r: 50, c: 9 });
    expect(navigate(at(50, 3), { key: "Home", ctrl: true }, ltr)?.active).toEqual({ r: 0, c: 0 });
    expect(navigate(at(50, 3), { key: "End", ctrl: true }, ltr)?.active).toEqual({ r: 99, c: 9 });
  });
  it("Enter moves down, Shift+Enter up", () => {
    expect(navigate(at(5, 5), { key: "Enter" }, ltr)?.active).toEqual({ r: 6, c: 5 });
    expect(navigate(at(5, 5), { key: "Enter", shift: true }, ltr)?.active).toEqual({ r: 4, c: 5 });
  });
  it("non-navigation keys are ignored", () => {
    expect(navigate(at(5, 5), { key: "a" }, ltr)).toBeNull();
    expect(navigate(at(5, 5), { key: "F2" }, ltr)).toBeNull();
  });
});

describe("range selection", () => {
  it("Shift+arrow extends from the anchor and keeps the active cell", () => {
    let s = at(5, 5);
    s = navigate(s, { key: "ArrowDown", shift: true }, ltr)!;
    s = navigate(s, { key: "ArrowRight", shift: true }, ltr)!;
    expect(s.active).toEqual({ r: 5, c: 5 });
    expect(boundsOf(s)).toEqual({ r0: 5, r1: 6, c0: 5, c1: 6 });
  });
  it("Shift+arrow in an RTL sheet extends toward what you see", () => {
    let s = at(5, 5);
    s = navigate(s, { key: "ArrowLeft", shift: true }, rtl)!;
    expect(boundsOf(s)).toEqual({ r0: 5, r1: 5, c0: 5, c1: 6 });
  });
  it("extending backwards gives normalized bounds", () => {
    let s = at(5, 5);
    s = navigate(s, { key: "ArrowUp", shift: true }, ltr)!;
    s = navigate(s, { key: "ArrowLeft", shift: true }, ltr)!;
    expect(boundsOf(s)).toEqual({ r0: 4, r1: 5, c0: 4, c1: 5 });
    expect(inRange(boundsOf(s), 4, 4)).toBe(true);
    expect(inRange(boundsOf(s), 6, 5)).toBe(false);
  });
  it("a plain arrow collapses the range", () => {
    let s = navigate(at(5, 5), { key: "ArrowDown", shift: true }, ltr)!;
    s = navigate(s, { key: "ArrowRight" }, ltr)!;
    expect(s.anchor).toEqual(s.active);
  });
  it("an empty sheet cannot be navigated out of bounds", () => {
    const empty: Dims = { rowCount: 0, colCount: 0, pageRows: 1, rtl: false };
    expect(navigate(at(0, 0), { key: "ArrowDown" }, empty)?.active).toEqual({ r: 0, c: 0 });
  });
});

describe("fill planning", () => {
  const src = { r0: 2, c0: 1, r1: 3, c1: 2 };
  it("a drag down or up continues the range along the longer way", () => {
    expect(fillTarget(src, { r: 7, c: 2 })).toMatchObject({ dir: "down", target: { r0: 4, r1: 7, c0: 1, c1: 2 } });
    expect(fillTarget(src, { r: 0, c: 1 })).toMatchObject({ dir: "up", target: { r0: 0, r1: 1, c0: 1, c1: 2 } });
  });
  it("a drag right or left", () => {
    expect(fillTarget(src, { r: 3, c: 6 })).toMatchObject({ dir: "right", target: { c0: 3, c1: 6, r0: 2, r1: 3 } });
    expect(fillTarget(src, { r: 2, c: 0 })).toMatchObject({ dir: "left", target: { c0: 0, c1: 0, r0: 2, r1: 3 } });
  });
  it("no plan when the pointer is still inside the range", () => {
    expect(fillTarget(src, { r: 3, c: 1 })).toBeNull();
  });
  it("Ctrl+D fills from the first row; one row copies the cell above", () => {
    expect(fillByKey({ r0: 1, c0: 0, r1: 4, c1: 0 }, "down")).toMatchObject({ source: { r0: 1, r1: 1 }, target: { r0: 2, r1: 4 } });
    expect(fillByKey({ r0: 5, c0: 2, r1: 5, c1: 3 }, "down")).toMatchObject({ source: { r0: 4, r1: 4 }, target: { r0: 5, r1: 5 } });
    expect(fillByKey({ r0: 0, c0: 0, r1: 0, c1: 0 }, "down")).toBeNull();
  });
  it("Ctrl+R fills to the right", () => {
    expect(fillByKey({ r0: 1, c0: 1, r1: 1, c1: 4 }, "right")).toMatchObject({ source: { c0: 1, c1: 1 }, target: { c0: 2, c1: 4 } });
    expect(fillByKey({ r0: 1, c0: 3, r1: 2, c1: 3 }, "right")).toMatchObject({ source: { c0: 2, c1: 2 } });
  });
});

describe("selecting several ranges with Ctrl", () => {
  const col = (c: number): Selection => ({ active: { r: 0, c }, anchor: { r: 0, c }, focus: { r: 99, c } });

  it("keeps the earlier range and adds the new one", () => {
    const s = addRange(col(1), col(4));
    expect(allBounds(s)).toEqual([{ r0: 0, r1: 99, c0: 1, c1: 1 }, { r0: 0, r1: 99, c0: 4, c1: 4 }]);
    expect(inAny(s, 5, 1)).toBe(true);
    expect(inAny(s, 5, 4)).toBe(true);
    expect(inAny(s, 5, 2)).toBe(false);
  });

  it("three ranges, and extending with Shift or arrow keys keeps them", () => {
    const s = addRange(addRange(col(1), col(3)), col(5));
    expect(allBounds(s)).toHaveLength(3);
    const moved = navigate(s, { key: "ArrowDown", shift: true }, { rowCount: 100, colCount: 10, pageRows: 10, rtl: false });
    expect(moved?.extra).toHaveLength(2);
  });

  it("a plain move or click starts over with one range", () => {
    const s = addRange(col(1), col(3));
    const moved = navigate(s, { key: "ArrowDown" }, { rowCount: 100, colCount: 10, pageRows: 10, rtl: false });
    expect(allBounds(moved!)).toHaveLength(1);
  });
});

describe("taking cells out of the selection (Ctrl+click)", () => {
  const sel = (r0: number, c0: number, r1: number, c1: number): Selection => ({ active: { r: r0, c: c0 }, anchor: { r: r0, c: c0 }, focus: { r: r1, c: c1 } });
  const cells = (s: Selection) => {
    const out: string[] = [];
    for (let r = 0; r < 6; r += 1) for (let c = 0; c < 6; c += 1) if (inAny(s, r, c)) out.push(`${r}:${c}`);
    return out;
  };

  it("takes one cell out of the middle of a range", () => {
    const next = deselect(sel(1, 1, 3, 3), { r0: 2, r1: 2, c0: 2, c1: 2 })!;
    expect(cells(next)).toHaveLength(8);
    expect(inAny(next, 2, 2)).toBe(false);
    expect(inAny(next, 1, 1)).toBe(true);
  });

  it("works across ranges kept apart and on a whole rectangle", () => {
    const two = addRange(sel(0, 0, 1, 1), sel(3, 3, 4, 4));
    const next = deselect(two, { r0: 1, r1: 3, c0: 1, c1: 3 })!;
    expect(cells(next).sort()).toEqual(["0:0", "0:1", "1:0", "3:4", "4:3", "4:4"].sort());
  });

  it("leaves the selection alone when nothing would be left, and keeps the cursor inside it", () => {
    expect(deselect(sel(2, 2, 2, 2), { r0: 2, r1: 2, c0: 2, c1: 2 })).toBeNull();
    const next = deselect(sel(0, 0, 0, 3), { r0: 0, r1: 0, c0: 0, c1: 0 })!; // the cursor's own cell goes
    expect(inAny(next, next.active.r, next.active.c)).toBe(true);
    expect(deselect(sel(0, 0, 1, 1), { r0: 4, r1: 4, c0: 4, c1: 4 }) && cells(deselect(sel(0, 0, 1, 1), { r0: 4, r1: 4, c0: 4, c1: 4 })!)).toHaveLength(4);
  });

  it("knows when a whole column is selected", () => {
    expect(covers(addRange(sel(0, 2, 2, 2), sel(3, 2, 5, 2)), { r0: 0, r1: 5, c0: 2, c1: 2 })).toBe(true);
    expect(covers(sel(0, 2, 4, 2), { r0: 0, r1: 5, c0: 2, c1: 2 })).toBe(false);
  });
});
