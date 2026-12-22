// What each right-click menu holds. One builder per place a person can click; each lists only the work that makes
// sense there. The page passes in what can be done (`actions`) and the tasks it already has (`tasks`), so a menu
// never offers something the page could not do.
import type { MenuEntry } from "@/components/ContextMenu";
import type { MessageKey } from "@/i18n";
import type { AreaTask, TaskKey } from "./areas";

export type Translate = (key: MessageKey, vars?: Record<string, string | number>) => string;

export interface MenuActions {
  copy(): void;
  cut(): void;
  paste(): void;
  pasteSpecial(): void;
  clear(): void;
  restructure(how: "insertRowAbove" | "insertRowBelow" | "deleteRows" | "insertColLeft" | "insertColRight" | "deleteCols"): void;
  freezeHere(): void;
  /** Opens the data-operation form for this operation (only offered when the catalog has it). */
  runOp(type: string): void;
  openHub(): void;
}

export interface MenuInput {
  t: Translate;
  actions: MenuActions;
  tasks: Partial<Record<TaskKey, AreaTask>>;
  /** Operation types the catalog offers, with their plain-language label. */
  ops: ReadonlyMap<string, string>;
  activeIsError: boolean;
}

const item = (id: string, label: string, onSelect: () => void, extra: Partial<Extract<MenuEntry, { kind: "item" }>> = {}): MenuEntry =>
  ({ kind: "item", id, label, onSelect, ...extra });
const sep = (id: string): MenuEntry => ({ kind: "sep", id });

function clipboard({ t, actions }: MenuInput): MenuEntry[] {
  return [
    item("cut", t("ctx.cut"), actions.cut, { hint: "Ctrl+X" }),
    item("copy", t("ctx.copy"), actions.copy, { hint: "Ctrl+C" }),
    item("paste", t("ctx.paste"), actions.paste, { hint: "Ctrl+V" }),
    item("pasteSpecial", t("ctx.pasteSpecial"), actions.pasteSpecial),
    item("clear", t("ctx.clear"), actions.clear, { hint: "Del" }),
  ];
}

function task(m: MenuInput, k: TaskKey, label?: string): MenuEntry[] {
  const tk = m.tasks[k];
  return tk ? [item(`task-${k}`, label ?? tk.label, tk.onClick, { disabled: tk.disabled })] : [];
}

function opItems(m: MenuInput, types: readonly string[]): MenuEntry[] {
  return types.flatMap((ty) => {
    const label = m.ops.get(ty);
    return label ? [item(`op-${ty}`, label, () => m.actions.runOp(ty))] : [];
  });
}

const hubEntry = (m: MenuInput): MenuEntry[] => [sep("hub-sep"), item("hub", m.t("ctx.hub"), m.actions.openHub, { hint: "Ctrl+K" })];

export function cellMenu(m: MenuInput): MenuEntry[] {
  const { t, actions } = m;
  return [
    ...clipboard(m),
    ...(m.activeIsError ? [sep("err-sep"), ...task(m, "explain")] : []),
    sep("structure-sep"),
    item("ins-row-above", t("structure.insertRowAbove"), () => actions.restructure("insertRowAbove")),
    item("ins-row-below", t("structure.insertRowBelow"), () => actions.restructure("insertRowBelow")),
    item("ins-col-left", t("structure.insertColLeft"), () => actions.restructure("insertColLeft")),
    item("ins-col-right", t("structure.insertColRight"), () => actions.restructure("insertColRight")),
    item("del-rows", t("structure.deleteRows"), () => actions.restructure("deleteRows"), { danger: true }),
    item("del-cols", t("structure.deleteCols"), () => actions.restructure("deleteCols"), { danger: true }),
    sep("tools-sep"),
    ...task(m, "filter"),
    ...task(m, "validation"),
    ...task(m, "condformat"),
    ...task(m, "textbox"),
    item("freeze-here", t("ctx.freezeHere"), actions.freezeHere),
    ...hubEntry(m),
  ];
}

export function columnMenu(m: MenuInput): MenuEntry[] {
  const { t, actions } = m;
  return [
    ...clipboard(m),
    sep("structure-sep"),
    item("ins-col-left", t("structure.insertColLeft"), () => actions.restructure("insertColLeft")),
    item("ins-col-right", t("structure.insertColRight"), () => actions.restructure("insertColRight")),
    item("del-cols", t("structure.deleteCols"), () => actions.restructure("deleteCols"), { danger: true }),
    sep("data-sep"),
    ...task(m, "filter"),
    ...opItems(m, ["sort", "clean_text", "split_column", "change_type", "convert_calendar", "remove_duplicates", "fill"]),
    ...hubEntry(m),
  ];
}

export function rowMenu(m: MenuInput): MenuEntry[] {
  const { t, actions } = m;
  return [
    ...clipboard(m),
    sep("structure-sep"),
    item("ins-row-above", t("structure.insertRowAbove"), () => actions.restructure("insertRowAbove")),
    item("ins-row-below", t("structure.insertRowBelow"), () => actions.restructure("insertRowBelow")),
    item("del-rows", t("structure.deleteRows"), () => actions.restructure("deleteRows"), { danger: true }),
    sep("height-sep"),
    ...task(m, "rowheight"),
    ...hubEntry(m),
  ];
}

/** The corner above the row numbers and the empty page around the sheet: whole-sheet jobs. */
export function sheetMenu(m: MenuInput): MenuEntry[] {
  return [
    ...task(m, "find"), ...task(m, "history"), ...task(m, "print"), ...task(m, "export"), ...task(m, "share"),
    ...hubEntry(m),
  ];
}

export interface TextBoxActions {
  edit(): void;
  larger(): void;
  smaller(): void;
  bold(): void;
  remove(): void;
}
export function textBoxMenu(t: Translate, a: TextBoxActions): MenuEntry[] {
  return [
    item("edit", t("ctx.editText"), a.edit),
    item("larger", t("textbox.larger"), a.larger),
    item("smaller", t("textbox.smaller"), a.smaller),
    item("bold", t("textbox.bold"), a.bold),
    sep("sep"),
    item("delete", t("textbox.delete"), a.remove, { danger: true }),
  ];
}

export interface ExcelChartActions { convert: (() => void) | null; hide(): void }
/** The menu of a chart that lives in the opened Excel file: it is shown as is; a Gridora copy is what can be edited. */
export function excelChartMenu(t: Translate, a: ExcelChartActions): MenuEntry[] {
  return [
    item("convert", a.convert ? t("sheetobj.convert") : t("sheetobj.convertNo"), a.convert ?? (() => undefined), { disabled: !a.convert }),
    sep("sep"),
    item("hide", t("sheetobj.hide"), a.hide),
  ];
}

export interface MyChartActions { edit(): void; fullscreen(): void; remove(): void }
/** The menu of one of our own charts drawn on the sheet. */
export function myChartMenu(t: Translate, a: MyChartActions): MenuEntry[] {
  return [
    item("edit", t("sheetobj.edit"), a.edit),
    item("full", t("sheetobj.fullscreen"), a.fullscreen),
    sep("sep"),
    item("off", t("sheetobj.removeFromSheet"), a.remove, { danger: true }),
  ];
}
