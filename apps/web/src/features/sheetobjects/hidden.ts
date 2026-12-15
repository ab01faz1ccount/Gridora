import { readChoice, writeChoice } from "@/state/prefs";
// Excel charts this person hid (or turned into charts of their own) on this device. A view choice only: the file is untouched.
const key = (wb: string) => `hiddenExcelCharts.${wb}`;

export function hiddenIds(wb: string): ReadonlySet<string> {
  try {
    const v: unknown = JSON.parse(readChoice(key(wb)) ?? "[]");
    return new Set(Array.isArray(v) ? v.filter((x): x is string => typeof x === "string") : []);
  } catch {
    return new Set();
  }
}

export function hideId(wb: string, id: string): ReadonlySet<string> {
  const next = new Set(hiddenIds(wb)).add(id);
  writeChoice(key(wb), JSON.stringify([...next])); // guarded: in a private window it is hidden until the page is reloaded
  return next;
}
