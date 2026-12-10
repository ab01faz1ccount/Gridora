/** Can this device draw 3D charts? Cheap check with a throw-away canvas; three.js is NOT loaded here. */
export type Level3D = "supported" | "limited" | "unsupported";
export interface Capability3D { level: Level3D; maxPixelRatio: number }

type Maker = () => { getContext(id: string): unknown } | null;

interface GL {
  getParameter(p: number): unknown;
  getExtension(n: string): { UNMASKED_RENDERER_WEBGL: number; loseContext(): void } | null;
  MAX_TEXTURE_SIZE: number;
}

const SOFTWARE = /swiftshader|llvmpipe|software|basic render/i;
const MAX_TEXTURE_SIZE = 0x0d33;

export function detect3D(make?: Maker): Capability3D {
  try {
    const canvas = make ? make() : (typeof document === "undefined" ? null : document.createElement("canvas"));
    const gl = (canvas?.getContext("webgl2") ?? canvas?.getContext("webgl")) as GL | null | undefined;
    if (!gl) return { level: "unsupported", maxPixelRatio: 1 };
    const size = Number(gl.getParameter(gl.MAX_TEXTURE_SIZE ?? MAX_TEXTURE_SIZE));
    const dbg = gl.getExtension("WEBGL_debug_renderer_info");
    const renderer = dbg ? String(gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL)) : "";
    (gl.getExtension("WEBGL_lose_context") as { loseContext(): void } | null)?.loseContext(); // the probe must not keep a GPU context alive
    const weak = SOFTWARE.test(renderer) || !(size >= 4096);
    return weak ? { level: "limited", maxPixelRatio: 1 } : { level: "supported", maxPixelRatio: 2 };
  } catch {
    return { level: "unsupported", maxPixelRatio: 1 };
  }
}

/** Chart types that have a meaningful 3D form (others stay 2D rather than get a decorative one). */
export const TYPES_3D: ReadonlySet<string> = new Set(["bar", "pie"]);
export const MAX_BARS_3D = 60;
