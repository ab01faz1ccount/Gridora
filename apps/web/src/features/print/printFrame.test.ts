import { describe, expect, it } from "vitest";
import { applyStyles, splitStyles } from "./printFrame";

describe("print under a strict style-src policy", () => {
  const html = `<!doctype html><html dir="rtl"><head><style>td { color: red; }</style></head><body><table><tr style="height:30px"><td style="font-weight:700">style="not an attribute &lt;b&gt;</td></tr></table></body></html>`;

  it("leaves no style element or style attribute in the markup that is loaded", () => {
    const { markup, css } = splitStyles(html);
    expect(markup).not.toContain("<style");
    expect(markup).not.toMatch(/<[^<>]*\sstyle="/);
    expect(css).toContain("td { color: red; }");
    expect(markup).toContain('dir="rtl"');
    expect(markup).toContain('style="not an attribute'); // cell text is not touched
  });

  it("puts the styles back through the CSSOM", () => {
    const { markup, css } = splitStyles(html);
    const doc = new DOMParser().parseFromString(markup, "text/html");
    applyStyles(doc, css);
    expect(doc.querySelector<HTMLElement>("tr")!.style.height).toBe("30px");
    expect(doc.querySelector<HTMLElement>("td")!.style.fontWeight).toBe("700");
    expect(doc.querySelector("style")?.textContent).toContain("color: red");
  });
});
