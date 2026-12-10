import * as THREE from "three";
import type { ChartData, ChartSpec } from "@contracts";

export interface Scene3D { dispose(): void }
export interface Hooks { onHover(text: string | null, x: number, y: number): void; onLost(): void }

const clamp = (v: number, a: number, b: number) => Math.min(b, Math.max(a, v));

function build(spec: ChartSpec, data: ChartData, colors: string[], fmt: (n: number) => string) {
  const root = new THREE.Group();
  const info = new Map<THREE.Object3D, { text: string; offset?: THREE.Vector3 }>();
  const color = (i: number) => new THREE.Color(colors[i % colors.length] ?? "#888888");
  if (spec.type === "pie") {
    const vals = (data.series[0]?.values ?? []).map((v) => Math.max(0, v ?? 0));
    const total = vals.reduce((a, b) => a + b, 0) || 1;
    let a0 = 0;
    vals.forEach((v, i) => {
      const a1 = a0 + (v / total) * Math.PI * 2;
      const hole = spec.options.donut ? 0.55 : 0;
      const shape = new THREE.Shape();
      shape.absarc(0, 0, 1, a0, a1, false);
      if (hole) shape.absarc(0, 0, hole, a1, a0, true); else shape.lineTo(0, 0);
      const mesh = new THREE.Mesh(new THREE.ExtrudeGeometry(shape, { depth: 0.35, bevelEnabled: false }),
        new THREE.MeshStandardMaterial({ color: color(i), roughness: 0.6 }));
      const mid = (a0 + a1) / 2;
      info.set(mesh, { text: `${String(data.categories[i])}: ${fmt(v)} (${Math.round((v / total) * 100)}%)`, offset: new THREE.Vector3(Math.cos(mid) * 0.18, Math.sin(mid) * 0.18, 0) });
      root.add(mesh);
      a0 = a1;
    });
    root.rotation.x = -Math.PI / 2.8;
  } else {
    const n = data.categories.length, m = data.series.length;
    const max = Math.max(1e-9, ...data.series.flatMap((s) => s.values.map((v) => Math.abs(v ?? 0))));
    const w = 0.8 / m, gap = 1.3;
    data.series.forEach((s, j) => s.values.forEach((v, i) => {
      const h = (Math.abs(v ?? 0) / max) * 4 || 0.001;
      const mesh = new THREE.Mesh(new THREE.BoxGeometry(w * 0.9, h, 0.8), new THREE.MeshStandardMaterial({ color: color(m > 1 ? j : i), roughness: 0.5 }));
      mesh.position.set((i - (n - 1) / 2) * gap + (j - (m - 1) / 2) * w, ((v ?? 0) < 0 ? -h : h) / 2, 0);
      info.set(mesh, { text: `${String(data.categories[i])}${m > 1 ? ` · ${s.name}` : ""}: ${v == null ? "–" : fmt(v)}` });
      root.add(mesh);
    }));
    const floor = new THREE.GridHelper(Math.max(8, n * gap + 2), Math.max(8, n + 2), 0x888888, 0x555555);
    root.add(floor);
    root.userData.extent = n * gap;
  }
  return { root, info };
}

export function mount3D(el: HTMLElement, spec: ChartSpec, data: ChartData, colors: string[], opts: { maxPixelRatio: number; fmt: (n: number) => string }, hooks: Hooks): Scene3D {
  const renderer = new THREE.WebGLRenderer({ antialias: opts.maxPixelRatio > 1, alpha: true });
  renderer.setPixelRatio(Math.min(opts.maxPixelRatio, window.devicePixelRatio || 1));
  const canvas = renderer.domElement;
  canvas.style.cssText = "width:100%;height:100%;display:block;touch-action:none;cursor:grab";
  el.appendChild(canvas);
  const scene = new THREE.Scene();
  const { root, info } = build(spec, data, colors, opts.fmt);
  scene.add(root);
  scene.add(new THREE.AmbientLight(0xffffff, 1.1));
  const sun = new THREE.DirectionalLight(0xffffff, 1.6);
  sun.position.set(4, 8, 6);
  scene.add(sun);
  const cam = new THREE.PerspectiveCamera(40, 1, 0.1, 200);
  const base = spec.type === "pie" ? 3.6 : clamp(Number(root.userData.extent ?? 8) * 1.35, 12, 60);
  let dist = base, yaw = spec.type === "pie" ? 0 : -0.5, pitch = spec.type === "pie" ? 0 : 0.5;
  let dirty = true, raf = 0, dead = false, selected: THREE.Object3D | null = null;
  const place = () => {
    root.rotation.y = spec.type === "pie" ? 0 : yaw;
    cam.position.set(0, spec.type === "pie" ? 0 : Math.sin(pitch) * dist, spec.type === "pie" ? dist : Math.cos(pitch) * dist);
    cam.lookAt(0, spec.type === "pie" ? 0 : 1.5, 0);
  };
  const size = () => {
    const w = el.clientWidth || 300, h = el.clientHeight || 200;
    renderer.setSize(w, h, false);
    cam.aspect = w / h; cam.updateProjectionMatrix(); dirty = true;
  };
  const frame = () => {
    raf = 0;
    if (dead || !dirty) return;
    dirty = false; place(); renderer.render(scene, cam);
  };
  const invalidate = () => { dirty = true; if (!raf && !dead) raf = requestAnimationFrame(frame); };
  const ro = new ResizeObserver(() => { size(); invalidate(); });
  ro.observe(el);
  const ray = new THREE.Raycaster(), ndc = new THREE.Vector2();
  const pick = (e: PointerEvent) => {
    const r = canvas.getBoundingClientRect();
    ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
    ray.setFromCamera(ndc, cam);
    return ray.intersectObjects([...info.keys()], false)[0]?.object ?? null;
  };
  let drag: { x: number; y: number; moved: boolean } | null = null;
  const down = (e: PointerEvent) => { drag = { x: e.clientX, y: e.clientY, moved: false }; canvas.setPointerCapture(e.pointerId); canvas.style.cursor = "grabbing"; };
  const move = (e: PointerEvent) => {
    if (drag) {
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true;
      if (spec.type !== "pie") { yaw += dx * 0.008; pitch = clamp(pitch + dy * 0.006, 0.05, 1.45); }
      drag.x = e.clientX; drag.y = e.clientY; invalidate(); return;
    }
    const hit = pick(e);
    const r = canvas.getBoundingClientRect();
    hooks.onHover(hit ? info.get(hit)!.text : null, e.clientX - r.left, e.clientY - r.top);
  };
  const up = (e: PointerEvent) => {
    const was = drag; drag = null; canvas.style.cursor = "grab";
    if (!was || was.moved || spec.type !== "pie") return;
    const hit = pick(e);  // a click pulls a pie segment out; clicking it again puts it back
    if (selected) selected.position.set(0, 0, 0);
    selected = hit && hit !== selected ? hit : null;
    if (selected) selected.position.copy(info.get(selected)!.offset ?? new THREE.Vector3());
    invalidate();
  };
  const wheel = (e: WheelEvent) => { e.preventDefault(); dist = clamp(dist * (e.deltaY > 0 ? 1.1 : 0.9), base * 0.4, base * 2.5); invalidate(); };
  const leave = () => hooks.onHover(null, 0, 0);
  const lost = (e: Event) => { e.preventDefault(); hooks.onLost(); };
  canvas.addEventListener("pointerdown", down); canvas.addEventListener("pointermove", move); canvas.addEventListener("pointerup", up);
  canvas.addEventListener("pointerleave", leave); canvas.addEventListener("wheel", wheel, { passive: false });
  canvas.addEventListener("webglcontextlost", lost);
  size(); invalidate();
  return {
    dispose() {
      dead = true; if (raf) cancelAnimationFrame(raf);
      ro.disconnect();
      canvas.removeEventListener("pointerdown", down); canvas.removeEventListener("pointermove", move); canvas.removeEventListener("pointerup", up);
      canvas.removeEventListener("pointerleave", leave); canvas.removeEventListener("wheel", wheel); canvas.removeEventListener("webglcontextlost", lost);
      scene.traverse((o) => { const m = o as THREE.Mesh; m.geometry?.dispose(); const mat = m.material; if (Array.isArray(mat)) mat.forEach((x) => x.dispose()); else mat?.dispose(); });
      renderer.dispose(); renderer.forceContextLoss(); canvas.remove();
    },
  };
}
