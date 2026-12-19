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
  /** Text printed at the top / bottom centre of every page (empty = nothing). */
  headerText: string;
  footerText: string;
  /** "Page 3 of 7" at the bottom of every page. */
  pageNumbers: boolean;
}

export const DEFAULT_SETUP: PageSetup = {
  paper: "A4", orientation: "auto", marginMm: 12, fit: "width", scalePct: 100, gridlines: true, headings: false, repeatHeader: true,
  headerText: "", footerText: "", pageNumbers: false,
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

/** A text as a CSS string literal (no way out of the quotes, no line breaks). */
export const cssString = (text: string): string => `"${text.replace(/[\\"]/g, "\\$&").replace(/[\r\n]+/g, " ")}"`;

const COUNTER_STYLE = { latin: "decimal", persian: "persian", arabic: "arabic-indic" } as const;

/** The @page rule for a plan, with the header, footer and page numbers as page-margin boxes. */
export function pageRule(s: PageSetup, p: PagePlan, digits: keyof typeof COUNTER_STYLE = "latin", pageWord = "Page", ofWord = "of"): string {
  const margin = Math.min(Math.max(s.marginMm, 0), 40);
  const style = COUNTER_STYLE[digits];
  const boxes: string[] = [];
  if (s.headerText.trim()) boxes.push(`@top-center { content: ${cssString(s.headerText.trim())}; font-size: 10pt; }`);
  const footer: string[] = [];
  if (s.footerText.trim()) footer.push(cssString(s.footerText.trim()));
  if (s.pageNumbers) {
    footer.push(`${cssString(`${pageWord} `)} counter(page, ${style}) ${cssString(` ${ofWord} `)} counter(pages, ${style})`);
  }
  if (footer.length) {
    // both: the text in the centre, the page number at the end side
    if (s.footerText.trim() && s.pageNumbers) {
      boxes.push(`@bottom-center { content: ${footer[0]}; font-size: 10pt; }`);
      boxes.push(`@bottom-right { content: ${footer[1]}; font-size: 10pt; }`);
    } else boxes.push(`@bottom-center { content: ${footer[0]}; font-size: 10pt; }`);
  }
  return `@page { size: ${s.paper} ${p.orientation}; margin: ${margin}mm; ${boxes.join(" ")} }`;
}
