// The deployed app sends `style-src 'self'` (deploy/nginx/snippets/security-headers.conf). That policy drops <style>
// elements and style="" attributes, including inside our print frame. Styles set through the CSSOM are allowed, so
// they are applied that way here instead of weakening the policy.

const STYLE_ATTR = "data-print-style";

/** Take the styles out of an HTML document: the markup to load, and the sheet text to apply afterwards. */
export function splitStyles(html: string): { markup: string; css: string } {
  const doc = new DOMParser().parseFromString(html.replace(/(<[^<>]*?)\sstyle="/g, `$1 ${STYLE_ATTR}="`), "text/html");
  let css = "";
  for (const el of Array.from(doc.querySelectorAll("style"))) {
    css += el.textContent ?? "";
    el.remove();
  }
  return { markup: `<!doctype html>${doc.documentElement.outerHTML}`, css };
}

/** Apply what `splitStyles` took out to the loaded document. */
export function applyStyles(doc: Document, css: string): void {
  const view = doc.defaultView;
  if (view && Array.isArray(doc.adoptedStyleSheets)) {
    const sheet = new view.CSSStyleSheet(); // must be made by the frame's own window
    sheet.replaceSync(css);
    doc.adoptedStyleSheets = [sheet];
  } else {
    const el = doc.createElement("style");
    el.textContent = css;
    doc.head.appendChild(el);
  }
  for (const el of Array.from(doc.querySelectorAll<HTMLElement>(`[${STYLE_ATTR}]`))) {
    el.style.cssText = el.getAttribute(STYLE_ATTR) ?? "";
  }
}

/** Print a finished HTML document through a hidden frame, then remove the frame. */
export function printDocument(html: string): Promise<void> {
  return new Promise((resolve) => {
    const frame = document.createElement("iframe");
    frame.setAttribute("aria-hidden", "true");
    frame.style.cssText = "position:fixed;inset-inline-end:0;inset-block-end:0;inline-size:0;block-size:0;border:0;";
    const { markup, css } = splitStyles(html);
    let done = false;
    const finish = () => {
      if (done) return;
      done = true;
      setTimeout(() => { frame.remove(); resolve(); }, 500);
    };
    frame.onload = () => {
      const w = frame.contentWindow;
      if (!w) { finish(); return; }
      applyStyles(w.document, css);
      w.onafterprint = finish;
      w.focus();
      w.print();
      setTimeout(finish, 60_000); // some browsers never report the end
    };
    frame.srcdoc = markup;
    document.body.appendChild(frame);
  });
}

/** Print what is on this page inside `selector` (a chart, for example) and nothing else. */
export function printElement(selector: string, pageCss: string): void {
  const css = `${pageCss}
@media print {
  body * { visibility: hidden !important; }
  ${selector}, ${selector} * { visibility: visible !important; }
  ${selector} { position: absolute !important; inset: 0 auto auto 0 !important; inline-size: 100% !important; box-shadow: none !important; border: 0 !important; }
}`;
  let remove: () => void;
  if (Array.isArray(document.adoptedStyleSheets)) {
    const sheet = new CSSStyleSheet();
    sheet.replaceSync(css);
    document.adoptedStyleSheets = [...document.adoptedStyleSheets, sheet];
    remove = () => {
      document.adoptedStyleSheets = document.adoptedStyleSheets.filter((x) => x !== sheet);
      window.removeEventListener("afterprint", remove);
    };
  } else {
    const style = document.createElement("style");
    style.dataset.printOnly = "";
    style.textContent = css;
    document.head.appendChild(style);
    remove = () => { style.remove(); window.removeEventListener("afterprint", remove); };
  }
  window.addEventListener("afterprint", remove);
  window.print();
  setTimeout(remove, 60_000);
}
