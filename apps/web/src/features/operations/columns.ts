import { columnLetters } from "@/grid/geometry";
// Column names of a sheet range, the way the data operations derive them from the header row
// (packages/dataops targets.py `_header_name_v` + de-duplication), so the pickers offer exactly
// the names the server will look for.
import type { Cell } from "@contracts";

export function headerName(cell: Cell | undefined, index: number): string {
  const v = cell?.v;
  if (v?.k === "str" && v.s.trim() !== "") return v.s.trim();
  if (v?.k === "num") return String(v.n);
  if (v?.k === "bool") return v.b ? "TRUE" : "FALSE";
  return `column_${index + 1}`;
}

export function dedupe(names: string[]): string[] {
  const seen = new Map<string, number>();
  return names.map((n) => {
    const count = (seen.get(n) ?? 0) + 1;
    seen.set(n, count);
    return count === 1 ? n : `${n}_${count}`;
  });
}

/** `cellAt(c)` gives the header-row cell of the c-th column of the range (0-based within the range). */
export function columnNames(width: number, hasHeader: boolean, cellAt: (i: number) => Cell | undefined): string[] {
  const raw = Array.from({ length: width }, (_, i) => (hasHeader ? headerName(cellAt(i), i) : `column_${i + 1}`));
  return dedupe(raw);
}

const SCAN_ROWS = 20;
const SCAN_COLS = 60;

const filled = (cell: Cell | undefined): boolean => {
  const v = cell?.v;
  return v !== undefined && !(v.k === "str" && v.s.trim() === "");
};

/**
 * Sheets from offices often have a title (and blank rows) above the real table. When a task would start on row 1,
 * this finds the row where the table really starts: the first row with two or more filled cells that comes after
 * rows holding at most one. Returns 0 when the top row already looks like a table header.
 */
export function tableTop(cellAt: (r: number, c: number) => Cell | undefined, rows: number, cols: number): number {
  const width = Math.min(cols, SCAN_COLS);
  const count = (r: number): number => {
    let n = 0;
    for (let c = 0; c < width; c++) if (filled(cellAt(r, c))) n++;
    return n;
  };
  if (count(0) >= 2) return 0;
  for (let r = 1; r < Math.min(rows, SCAN_ROWS); r++) if (count(r) >= 2) return r;
  return 0;
}

/**
 * The columns of the table a header row belongs to: from the picked columns outwards while the header row has
 * text. Tasks that reorder or drop whole rows (sort, remove duplicates) must work on all of them, otherwise the
 * picked column moves and the rest of every row stays behind.
 */
export function tableColumns(
  cellAt: (r: number, c: number) => Cell | undefined, headerRow: number, c0: number, c1: number, cols: number,
): { c0: number; c1: number } {
  let a = c0;
  let b = c1;
  while (a > 0 && filled(cellAt(headerRow, a - 1))) a--;
  while (b < cols - 1 && filled(cellAt(headerRow, b + 1))) b++;
  return { c0: a, c1: b };
}

/** "C1:C7" widened to every column of its table ("A1:D7"), or null when there is nothing to add. */
export function wholeTableRef(ref: string, cellAt: (r: number, c: number) => Cell | undefined, cols: number): string | null {
  const m = /^\$?([A-Z]{1,3})\$?(\d+):\$?([A-Z]{1,3})\$?(\d+)$/i.exec(ref.trim());
  if (!m) return null;
  const col = (s: string) => [...s.toUpperCase()].reduce((n, ch) => n * 26 + ch.charCodeAt(0) - 64, 0) - 1;
  const c0 = col(m[1]!);
  const c1 = col(m[3]!);
  const wide = tableColumns(cellAt, Number(m[2]) - 1, c0, c1, cols);
  if (wide.c0 === c0 && wide.c1 === c1) return null;
  return `${columnLetters(wide.c0)}${m[2]}:${columnLetters(wide.c1)}${m[4]}`;
}
