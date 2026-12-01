import { describe, expect, it } from "vitest";
import { approach, edges, spherePoints, targetFor } from "./orb";

describe("orb maths", () => {
  it("puts every point on the unit sphere", () => {
    for (const p of spherePoints(20)) expect(Math.hypot(p.x, p.y, p.z)).toBeCloseTo(1, 6);
  });
  it("wires only near neighbours", () => {
    const pts = spherePoints(20);
    const w = edges(pts, 0.95);
    expect(w.length).toBeGreaterThan(10);
    expect(w.length).toBeLessThan(190);
  });
  it("approaches its target without overshooting", () => {
    expect(approach(0, 1, 0.1, 3)).toBeGreaterThan(0);
    expect(approach(0, 1, 0.1, 3)).toBeLessThan(1);
    expect(approach(1, 1, 0.1, 3)).toBe(1);
  });
  it("settles still and green on success", () => {
    const t = targetFor("success", 5);
    expect(t.speed).toBe(0);
    expect(t.calm).toBe(1);
    expect(t.color[1]).toBeGreaterThan(t.color[0]);
  });
  it("is red, fast and shaking for one second on error, then calms down", () => {
    const early = targetFor("error", 0.1);
    expect(early.speed).toBeGreaterThan(targetFor("idle", 0).speed * 3);
    expect(early.shake).toBeGreaterThan(0.5);
    expect(early.color[0]).toBeGreaterThan(early.color[1]);
    const late = targetFor("error", 1.2);
    expect(late.shake).toBe(0);
    expect(late.speed).toBeLessThan(early.speed);
  });
});
