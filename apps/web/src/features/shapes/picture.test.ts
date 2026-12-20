import { describe, expect, it } from "vitest";
import { scaleDown } from "./picture";

describe("scaleDown", () => {
  it("keeps small pictures as they are", () => expect(scaleDown(300, 200)).toEqual({ w: 300, h: 200 }));
  it("shrinks big ones by their longer side, keeping the proportions", () => {
    expect(scaleDown(4000, 2000)).toEqual({ w: 800, h: 400 });
    expect(scaleDown(1000, 3000, 600)).toEqual({ w: 200, h: 600 });
  });
  it("never goes below one pixel", () => expect(scaleDown(5000, 1)).toEqual({ w: 800, h: 1 }));
});
