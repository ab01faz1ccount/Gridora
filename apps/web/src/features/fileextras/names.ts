import type { DefinedName, SheetMeta } from "@contracts";
import { parseSpan } from "@/features/sheetobjects/pivot";

/** The place a named range points at, when it is a plain range on a sheet of this file ("Sheet1!$A$1:$B$4"); null otherwise. */
export function nameTarget(n: DefinedName, sheets: SheetMeta[]): { sheetId: string; r: number; c: number } | null {
  const m = /^(?:'((?:[^']|'')+)'|([^'!]+))!(.+)$/.exec(n.ref.replace(/^=/, ""));
  if (!m) return null;
  const sheet = sheets.find((s) => s.name.toLowerCase() === (m[1] ?? m[2] ?? "").replace(/''/g, "'").toLowerCase());
  const span = parseSpan(m[3] ?? "");
  return sheet && span ? { sheetId: sheet.id, r: span.r0, c: span.c0 } : null;
}
