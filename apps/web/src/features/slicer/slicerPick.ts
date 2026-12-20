// What a click on a slicer button means, as pure functions (tested without the page).
import type { Criterion, FilterEntry } from "@/features/workbook/FilterMenu";
import { criterionFor } from "@/features/workbook/FilterMenu";

/**
 * Click: only that value. Ctrl/Shift/Cmd-click: add it to the chosen ones or take it away (when it is the
 * last chosen one the slicer goes back to "everything"). Clicking the only chosen value clears the filter.
 * Returns the criterion for the column (null = no filter).
 */
export function afterClick(
  entries: readonly FilterEntry[], current: ReadonlySet<string>, key: string, multi: boolean, truncated: boolean,
): Criterion | null {
  const all = entries.every((e) => current.has(e.key));
  let next: Set<string>;
  if (multi) {
    next = all ? new Set([key]) : new Set(current);
    if (!all) {
      if (next.has(key)) next.delete(key);
      else next.add(key);
    }
  } else {
    next = !all && current.size === 1 && current.has(key) ? new Set(entries.map((e) => e.key)) : new Set([key]);
  }
  if (next.size === 0) next = new Set(entries.map((e) => e.key));
  return criterionFor(entries, next, truncated);
}
