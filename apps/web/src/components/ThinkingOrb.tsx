import { useEffect, useRef } from "react";
import { useTheme } from "@/state/theme";
import { approach, edges, spherePoints, targetFor, COLORS, type OrbState, type Rgb } from "./orb";

const DOTS = 20;
const POINTS = spherePoints(DOTS);
const WIRES = edges(POINTS, 0.95);

/**
 * A constellation that wires itself on a turning sphere. It reacts to the sign-in:
 * idle = slow turning, success = it settles to a still green shape, error = red and shakes faster for one second.
 */
export function ThinkingOrb({ state, size = 360 }: { state: OrbState; size?: number }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const light = useTheme((s) => s.theme === "light");
  const lightRef = useRef(light);
  const stateRef = useRef<{ state: OrbState; since: number }>({ state, since: 0 });
  useEffect(() => {
    lightRef.current = light;
  }, [light]);

  useEffect(() => {
    stateRef.current = { state, since: performance.now() };
  }, [state]);

  useEffect(() => {
    const el = canvas.current;
    const ctx = el?.getContext("2d");
    if (!el || !ctx) return;
    const calm = typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    el.width = size * dpr;
    el.height = size * dpr;
    ctx.scale(dpr, dpr);

    let angle = 0;
    let speed = 0.5;
    let calmness = 0;
    let color: Rgb = [...COLORS.idle];
    let last = performance.now();
    let raf = 0;

    const draw = (now: number) => {
      const dt = Math.min((now - last) / 1000, 0.05);
      last = now;
      const cur = stateRef.current;
      const tg = targetFor(cur.state, (now - cur.since) / 1000, lightRef.current);
      speed = approach(speed, tg.speed, dt, 3);
      calmness = approach(calmness, tg.calm, dt, 2.5);
      color = color.map((c, i) => approach(c, tg.color[i]!, dt, 10)) as Rgb;
      angle += speed * dt;

      const cx = size / 2;
      const R = size * 0.37;
      const shake = calm ? 0 : tg.shake * size * 0.02;
      ctx.clearRect(0, 0, size, size);
      const sin = Math.sin(angle);
      const cos = Math.cos(angle);
      const tilt = 0.45;
      const ct = Math.cos(tilt);
      const st = Math.sin(tilt);
      const proj = POINTS.map((p, i) => {
        const x1 = p.x * cos + p.z * sin;
        const z1 = -p.x * sin + p.z * cos;
        const y2 = p.y * ct - z1 * st;
        const z2 = p.y * st + z1 * ct;
        const j = shake ? Math.sin(now / 17 + i * 3.1) * shake : 0;
        const k = shake ? Math.cos(now / 13 + i * 1.7) * shake : 0;
        const breathe = 1 + (1 - calmness) * 0.04 * Math.sin(now / 700 + i);
        return { x: cx + x1 * R * breathe + j, y: cx + y2 * R * breathe + k, z: z2 };
      });
      const rgb = `${Math.round(color[0])}, ${Math.round(color[1])}, ${Math.round(color[2])}`;
      WIRES.forEach(([a, b], n) => {
        const pa = proj[a]!;
        const pb = proj[b]!;
        const depth = (pa.z + pb.z) / 2;
        const pulse = 0.5 + 0.5 * Math.sin(now / 600 + n * 1.3);
        const alpha = (0.2 + 0.5 * (1 - calmness) * pulse + 0.35 * calmness) * (0.45 + 0.55 * (depth + 1) / 2);
        ctx.strokeStyle = `rgba(${rgb}, ${alpha.toFixed(3)})`;
        ctx.lineWidth = 1.4;
        ctx.beginPath();
        ctx.moveTo(pa.x, pa.y);
        ctx.lineTo(pb.x, pb.y);
        ctx.stroke();
      });
      [...proj].sort((a, b) => a.z - b.z).forEach((p) => {
        const near = (p.z + 1) / 2;
        ctx.fillStyle = `rgba(${rgb}, ${(0.4 + 0.6 * near).toFixed(3)})`;
        ctx.beginPath();
        ctx.arc(p.x, p.y, 2.5 + 3.5 * near, 0, Math.PI * 2);
        ctx.fill();
      });
      if (!calm) raf = requestAnimationFrame(draw);
    };

    if (calm) {
      // reduced motion: no loop; draw the settled frame for the current state, and again when it changes
      speed = 0;
      draw(performance.now());
      const id = window.setInterval(() => {
        last = performance.now();
        draw(last + 1000);
      }, 400);
      return () => window.clearInterval(id);
    }
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [size]);

  return <canvas ref={canvas} className="orb" style={{ inlineSize: size, blockSize: size }} aria-hidden="true" />;
}
