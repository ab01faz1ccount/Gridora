/** Print a finished HTML document through a hidden frame, then remove the frame. */
export function printDocument(html: string): Promise<void> {
  return new Promise((resolve) => {
    const frame = document.createElement("iframe");
    frame.setAttribute("aria-hidden", "true");
    frame.style.cssText = "position:fixed;inset-inline-end:0;inset-block-end:0;inline-size:0;block-size:0;border:0;";
    let done = false;
    const finish = () => {
      if (done) return;
      done = true;
      setTimeout(() => { frame.remove(); resolve(); }, 500);
    };
    frame.onload = () => {
      const w = frame.contentWindow;
      if (!w) { finish(); return; }
      w.onafterprint = finish;
      w.focus();
      w.print();
      setTimeout(finish, 60_000); // some browsers never report the end
    };
    frame.srcdoc = html;
    document.body.appendChild(frame);
  });
}

/** Print what is on this page inside `selector` (a chart, for example) and nothing else. */
export function printElement(selector: string, pageCss: string): void {
  const style = document.createElement("style");
  style.dataset.printOnly = "";
  style.textContent = `${pageCss}
@media print {
  body * { visibility: hidden !important; }
  ${selector}, ${selector} * { visibility: visible !important; }
  ${selector} { position: absolute !important; inset: 0 auto auto 0 !important; inline-size: 100% !important; box-shadow: none !important; border: 0 !important; }
}`;
  document.head.appendChild(style);
  const remove = () => { style.remove(); window.removeEventListener("afterprint", remove); };
  window.addEventListener("afterprint", remove);
  window.print();
  setTimeout(remove, 60_000);
}
