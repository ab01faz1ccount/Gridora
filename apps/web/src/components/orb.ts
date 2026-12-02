// Maths of the thinking orb: a small constellation of dots on a turning sphere, wired to its
// neighbours. Pure functions, so they can be tested without a canvas.
export type OrbState = "idle" | "success" | "error";
export interface Vec { x: number; y: number; z: number }

/** n points spread evenly over a unit sphere (Fibonacci lattice). */
export function spherePoints(n: number): Vec[] {
  const golden = Math.PI * (3 - Math.sqrt(5));
  return Array.from({ length: n }, (_, i) => {
    const y = 1 - (2 * (i + 0.5)) / n;
    const r = Math.sqrt(1 - y * y);
    return { x: Math.cos(golden * i) * r, y, z: Math.sin(golden * i) * r };
  });
}

/** Index pairs closer than maxDist: the wires of the constellation. */
export function edges(points: Vec[], maxDist: number): [number, number][] {
  const out: [number, number][] = [];
  for (let i = 0; i < points.length; i++) {
    for (let j = i + 1; j < points.length; j++) {
      const a = points[i]!;
      const b = points[j]!;
      if (Math.hypot(a.x - b.x, a.y - b.y, a.z - b.z) <= maxDist) out.push([i, j]);
    }
  }
  return out;
}

/** Frame-rate independent ease of `cur` towards `target`. */
export function approach(cur: number, target: number, dt: number, rate: number): number {
  return target + (cur - target) * Math.exp(-rate * dt);
}

export type Rgb = [number, number, number];
export const COLORS: Record<OrbState, Rgb> = {
  idle: [201, 208, 214],
  success: [199, 255, 46],
  error: [255, 90, 77],
};

/** Darker tones for the light theme, where pale grey and lime would vanish on white. */
export const COLORS_LIGHT: Record<OrbState, Rgb> = {
  idle: [58, 64, 70],
  success: [76, 150, 20],
  error: [200, 40, 30],
};

export interface Target { speed: number; shake: number; calm: number; color: Rgb }

/** What the orb should be doing `sinceChange` seconds after entering `state`. */
export function targetFor(state: OrbState, sinceChange: number, light = false): Target {
  const COLORS_ = light ? COLORS_LIGHT : COLORS;
  if (state === "success") return { speed: 0, shake: 0, calm: 1, color: COLORS_.success };
  if (state === "error") {
    const live = sinceChange < 1;
    return { speed: live ? 3.4 : 0.5, shake: live ? 1 - sinceChange : 0, calm: 0, color: live ? COLORS_.error : COLORS_.idle };
  }
  return { speed: 0.5, shake: 0, calm: 0, color: COLORS_.idle };
}
