import type { WorkbookEditor } from "@/grid/editing";
import { linksPath, type AddResult, type PriceUnit, type RefreshResult } from "./priceApi";

/** Read the price at `url` into the cell (rial, one undoable edit) and remember the link. */
export function addPriceLink(editor: WorkbookEditor, sheetId: string, at: { r: number; c: number; url: string }, unit: PriceUnit | null) {
  return editor.writeWrapped<AddResult & { result: NonNullable<AddResult["result"]> }>(
    linksPath(editor.workbookId, sheetId),
    (base_seq) => ({ base_seq, r: at.r, c: at.c, url: at.url.trim(), unit }),
    "PUT",
  );
}

/** Update every price of the sheet from its link. */
export function refreshPrices(editor: WorkbookEditor, sheetId: string) {
  return editor.writeWrapped<RefreshResult>(`${linksPath(editor.workbookId, sheetId)}/refresh`, (base_seq) => ({ base_seq }));
}
