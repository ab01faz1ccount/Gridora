// Page settings for printing, like Excel's Page Layout: paper, direction, margins and how the sheet is fitted to the page.
export type Paper = "A4" | "A3" | "A5" | "Letter" | "Legal";
export type Orientation = "auto" | "portrait" | "landscape";
export type Fit = "width" | "page" | "none";

/** Paper sizes in millimetres, portrait (width, height). */
export const PAPER_MM: Record<Paper, readonly [number, number]> = {
  A4: [210, 297], A3: [297, 420], A5: [148, 210], Letter: [216, 279], Legal: [216, 356],
};

export interface PageSetup {
  paper: Paper;
  orientation: Orientation;
  marginMm: number;
  fit: Fit;
  /** Used when `fit` is "none". */
  scalePct: number;
  gridlines: boolean;
  headings: boolean;
  /** Repeat the first printed row at the top of every page. */
  repeatHeader: boolean;
}

export const DEFAULT_SETUP: PageSetup = {
  paper: "A4", orientation: "auto", marginMm: 12, fit: "width", scalePct: 100, gridlines: true, headings: false, repeatHeader: true,
};

export const mmToPx = (mm: number): number => (mm * 96) / 25.4;

export interface PagePlan {
  orientation: "portrait" | "landscape";
  /** CSS size of the printable area at this orientation, in px. */
  areaW: number;
  areaH: number;
  scale: number;
}

const MIN_SCALE = 0.2;

/** Pick direction and zoom so that the content ends up whole on the paper, never cut off at the side. */
export function planPage(s: PageSetup, contentW: number, contentH: number): PagePlan {
  const [pw, ph] = PAPER_MM[s.paper];
  const margin = Math.min(Math.max(s.marginMm, 0), 40);
  const area = (o: "portrait" | "landscape") => {
    const w = (o === "portrait" ? pw : ph) - 2 * margin;
    const h = (o === "portrait" ? ph : pw) - 2 * margin;
    return { w: mmToPx(w), h: mmToPx(h) };
  };
  const scaleFor = (o: "portrait" | "landscape"): number => {
    if (s.fit === "none") return Math.max(0.1, Math.min(s.scalePct, 400) / 100);
    const a = area(o);
    const byWidth = a.w / Math.max(contentW, 1);
    const raw = s.fit === "page" ? Math.min(byWidth, a.h / Math.max(contentH, 1)) : byWidth;
    return Math.max(MIN_SCALE, Math.min(1, raw));
  };
  let orientation: "portrait" | "landscape";
  if (s.orientation !== "auto") orientation = s.orientation;
  else {
    // the direction in which more of the sheet is readable; portrait when it makes no difference
    orientation = scaleFor("landscape") > scaleFor("portrait") + 0.01 ? "landscape" : "portrait";
  }
  const a = area(orientation);
  return { orientation, areaW: a.w, areaH: a.h, scale: scaleFor(orientation) };
}

/** The @page rule for a plan. */
export const pageRule = (s: PageSetup, p: PagePlan): string => `@page { size: ${s.paper} ${p.orientation}; margin: ${Math.min(Math.max(s.marginMm, 0), 40)}mm; }`;
