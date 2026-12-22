// Pasting cells you copied inside the sheet: values only, look only, or both. The choice can be remembered.
import type { RangeBounds } from "@/grid/selection";

export type PasteMode = "values" | "formats" | "both";
export const MODES: readonly PasteMode[] = ["both", "values", "formats"];
const KEY = "gridora.pasteMode";

export function readMode(): PasteMode | null {
  try {
    const v = window.localStorage.getItem(KEY);
    return v === "values" || v === "formats" || v === "both" ? v : null;
  } catch {
    return null;
  }
}

export function writeMode(m: PasteMode | null): void {
  try {
    if (m === null) window.localStorage.removeItem(KEY);
    else window.localStorage.setItem(KEY, m);
  } catch {
    /* not remembered */
  }
}

/** What was last copied in this workbook (any sheet): where it was and the text that went to the clipboard. */
export interface Copied { sheetId: string; bounds: RangeBounds; text: string }

/** Pasting what we copied ourselves (the clipboard text is the same, even from another sheet): the look is still known. */
export const isOwnCopy = (c: Copied | null, text: string): c is Copied => c !== null && c.text === text;

// Kept outside the page: switching sheet remounts it, and a copy must survive that.
let last: (Copied & { workbookId: string }) | null = null;
export const rememberCopy = (workbookId: string, c: Copied): void => { last = { ...c, workbookId }; };
export const lastCopy = (workbookId: string): Copied | null => (last && last.workbookId === workbookId ? last : null);
