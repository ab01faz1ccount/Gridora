import { describe, expect, it } from "vitest";
import { detect3D, TYPES_3D } from "./capability";

const gl = (over: Record<string, unknown> = {}) => ({
  MAX_TEXTURE_SIZE: 1, getParameter: (p: number) => (p === 7 ? "NVIDIA GPU" : over.size ?? 16384),
  getExtension: (n: string) => (n === "WEBGL_debug_renderer_info" ? { UNMASKED_RENDERER_WEBGL: 7, loseContext() {} } : { loseContext() {} }), ...over,
});

describe("detect3D", () => {
  it("is unsupported without WebGL and never throws", () => {
    expect(detect3D(() => ({ getContext: () => null })).level).toBe("unsupported");
    expect(detect3D(() => { throw new Error("no"); }).level).toBe("unsupported");
  });
  it("is supported on a normal GPU", () => {
    expect(detect3D(() => ({ getContext: () => gl() }))).toEqual({ level: "supported", maxPixelRatio: 2 });
  });
  it("is limited for software rendering or tiny textures, with a lower pixel ratio", () => {
    const soft = gl({ getParameter: (p: number) => (p === 7 ? "Google SwiftShader" : 16384) });
    expect(detect3D(() => ({ getContext: () => soft }))).toEqual({ level: "limited", maxPixelRatio: 1 });
    expect(detect3D(() => ({ getContext: () => gl({ getParameter: (p: number) => (p === 7 ? "GPU" : 1024) }) })).level).toBe("limited");
  });
  it("only bar and pie get a 3D form", () => {
    expect([...TYPES_3D].sort()).toEqual(["bar", "pie"]);
  });
});
