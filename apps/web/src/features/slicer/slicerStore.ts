/** Which columns have a slicer, remembered in this browser per file and sheet. Storage can be unavailable: then they last until the page closes. */
export type StoreKind = "slicers" | "timelines";
const key = (workbookId: string, sheetId: string, kind: StoreKind) => `gridora.${kind}.${workbookId}.${sheetId}`;

export function readSlicers(workbookId: string, sheetId: string, kind: StoreKind = "slicers"): number[] {
  try {
    const raw = window.localStorage.getItem(key(workbookId, sheetId, kind));
    const list: unknown = raw ? JSON.parse(raw) : [];
    return Array.isArray(list) ? list.filter((x): x is number => Number.isInteger(x)) : [];
  } catch {
    return [];
  }
}

export function writeSlicers(workbookId: string, sheetId: string, cols: number[], kind: StoreKind = "slicers"): void {
  try {
    if (cols.length === 0) window.localStorage.removeItem(key(workbookId, sheetId, kind));
    else window.localStorage.setItem(key(workbookId, sheetId, kind), JSON.stringify(cols));
  } catch {
    /* not remembered */
  }
}
