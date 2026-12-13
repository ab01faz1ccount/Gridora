import { describe, expect, it } from "vitest";
import en from "@/i18n/en.json";
import fa from "@/i18n/fa.json";
import { AREAS, AREA_KEYS, TASK_ICONS } from "./areas";

describe("areas", () => {
  it("puts every task in exactly one area", () => {
    const all = AREA_KEYS.flatMap((a) => [...AREAS[a]]);
    expect(new Set(all).size).toBe(all.length);
    expect([...all].sort()).toEqual(Object.keys(TASK_ICONS).sort());
  });
  it("names every area in both languages", () => {
    for (const k of AREA_KEYS) {
      expect((en as Record<string, string>)[`area.${k}`]).toBeTruthy();
      expect((fa as Record<string, string>)[`area.${k}`]).toBeTruthy();
    }
  });
  it("describes every hub task in both languages (operations come from the catalog)", () => {
    for (const k of Object.keys(TASK_ICONS)) {
      if (k === "operations") continue;
      expect((en as Record<string, string>)[`hub.desc.${k}`], k).toBeTruthy();
      expect((fa as Record<string, string>)[`hub.desc.${k}`], k).toBeTruthy();
    }
  });
});
