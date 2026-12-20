/** Which columns have a slicer, remembered in this browser per file and sheet. Storage can be unavailable: then they last until the page closes. */
const key = (workbookId: string, sheetId: string) => `gridora.slicers.${workbookId}.${sheetId}`;

export function readSlicers(workbookId: string, sheetId: string): number[] {
  try {
    const raw = window.localStorage.getItem(key(workbookId, sheetId));
    const list: unknown = raw ? JSON.parse(raw) : [];
    return Array.isArray(list) ? list.filter((x): x is number => Number.isInteger(x)) : [];
  } catch {
    return [];
  }
}

export function writeSlicers(workbookId: string, sheetId: string, cols: number[]): void {
  try {
    if (cols.length === 0) window.localStorage.removeItem(key(workbookId, sheetId));
    else window.localStorage.setItem(key(workbookId, sheetId), JSON.stringify(cols));
  } catch {
    /* not remembered */
  }
}
