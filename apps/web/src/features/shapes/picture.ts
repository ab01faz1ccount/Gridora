// Turns a chosen image file into a small data URL that the server accepts (PNG/JPEG, at most ~330 KB, 800 px wide).
import { MAX_DATA } from "./shapeApi";

const MAX_SIDE = 800;

export interface Prepared { data: string; w: number; h: number }

/** Scale `w` x `h` down so that neither side exceeds `max`, keeping the proportions. */
export function scaleDown(w: number, h: number, max = MAX_SIDE): { w: number; h: number } {
  const k = Math.min(1, max / Math.max(w, h));
  return { w: Math.max(1, Math.round(w * k)), h: Math.max(1, Math.round(h * k)) };
}

export async function preparePicture(file: File): Promise<Prepared | null> {
  if (!/^image\/(png|jpeg|gif|webp)$/.test(file.type)) return null;
  const bmp = await createImageBitmap(file);
  let side = MAX_SIDE;
  for (let attempt = 0; attempt < 6; attempt++) {
    const { w, h } = scaleDown(bmp.width, bmp.height, side);
    const canvas = document.createElement("canvas");
    canvas.width = w; canvas.height = h;
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;
    ctx.drawImage(bmp, 0, 0, w, h);
    const png = file.type === "image/png" || file.type === "image/gif";
    for (const q of png ? [undefined] : [0.9, 0.75, 0.6]) {
      const data = png ? canvas.toDataURL("image/png") : canvas.toDataURL("image/jpeg", q);
      if (data.length <= MAX_DATA) return { data, w, h };
    }
    side = Math.round(side * 0.7);
  }
  return null;
}
