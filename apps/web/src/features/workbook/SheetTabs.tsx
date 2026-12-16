/** The sheet tabs under the grid: switch, add, and (right-click, long touch, the menu key) rename, move, hide, delete. */
import { useRef, useState } from "react";
import type { SheetMeta } from "@contracts";
import { ContextMenu, type MenuEntry } from "@/components/ContextMenu";
import { Button } from "@/components/Button";
import { PanelModal } from "@/components/PanelModal";
import { errorKey } from "@/api/errors";
import { useT } from "@/i18n";
import { useUi } from "@/state/ui";
import type { WorkbookEditor } from "@/grid/editing";
import { SheetDeletePanel, SheetNamePanel } from "./SheetPanels";

type Dialog = { kind: "rename" | "delete" | "copy"; sheet: SheetMeta } | null;
type Open = { x: number; y: number; label: string; entries: MenuEntry[] } | null;

export function SheetTabs({ sheets, activeId, editor, onSelect, extraEntries }: {
  sheets: SheetMeta[]; activeId: string; editor: WorkbookEditor; onSelect: (id: string) => void;
  /** whole-sheet work (find, history, print, ...) that closes every tab menu */
  extraEntries?: () => MenuEntry[];
}) {
  const t = useT();
  const [dialog, setDialog] = useState<Dialog>(null);
  const [menu, setMenu] = useState<Open>(null);
  const press = useRef<number | null>(null);
  const visible = sheets.filter((s) => s.visible === "visible");
  const hidden = sheets.filter((s) => s.visible !== "visible");

  const run = (body: Record<string, unknown>): Promise<string | undefined> =>
    editor
      .writeResult(`/workbooks/${editor.workbookId}/sheet-ops`, (base_seq) => ({ base_seq, ...body }))
      .then((res) => res?.sheet_id)
      .catch((e: unknown) => { useUi.getState().pushToast("error", t(errorKey(e))); throw e; });

  const freeName = () => {
    const taken = new Set(sheets.map((s) => s.name.toLowerCase()));
    let n = sheets.length + 1;
    while (taken.has(t("sheet.defaultName", { n }).toLowerCase())) n += 1;
    return t("sheet.defaultName", { n });
  };
  const add = () => { void run({ op: "add", name: freeName() }).then((id) => { if (id) onSelect(id); }, () => undefined); };

  /** "Sheet1 (2)": the first free name, within Excel's 31 characters */
  const copyName = (from: string) => {
    const taken = new Set(sheets.map((s) => s.name.toLowerCase()));
    for (let n = 2; ; n += 1) {
      const tail = ` (${n})`;
      const name = from.slice(0, 31 - tail.length).trimEnd() + tail;
      if (!taken.has(name.toLowerCase())) return name;
    }
  };
  const entriesFor = (s: SheetMeta): MenuEntry[] => {
    const at = sheets.findIndex((x) => x.id === s.id);
    return [
      { kind: "item", id: "rename", label: t("sheet.rename"), onSelect: () => setDialog({ kind: "rename", sheet: s }) },
      { kind: "item", id: "copy", label: t("sheet.copy"), onSelect: () => setDialog({ kind: "copy", sheet: s }) },
      { kind: "item", id: "before", label: t("sheet.moveBefore"), disabled: at <= 0, onSelect: () => { void run({ op: "move", sheet_id: s.id, to: at - 1 }).catch(() => undefined); } },
      { kind: "item", id: "after", label: t("sheet.moveAfter"), disabled: at >= sheets.length - 1, onSelect: () => { void run({ op: "move", sheet_id: s.id, to: at + 1 }).catch(() => undefined); } },
      { kind: "item", id: "hide", label: t("sheet.hide"), disabled: visible.length < 2, onSelect: () => { void run({ op: "visible", sheet_id: s.id, visible: "hidden" }).catch(() => undefined); } },
      { kind: "sep", id: "sep-delete" },
      { kind: "item", id: "delete", label: t("sheet.delete"), danger: true, disabled: sheets.length < 2, onSelect: () => setDialog({ kind: "delete", sheet: s }) },
    ];
  };
  const hiddenEntries = (): MenuEntry[] => hidden.length === 0 ? [] : [
    { kind: "heading", id: "hh", label: t("sheet.hiddenHeading") },
    ...hidden.map((s): MenuEntry => ({ kind: "item", id: `show-${s.id}`, label: t("sheet.show", { name: s.name }), onSelect: () => { void run({ op: "visible", sheet_id: s.id, visible: "visible" }).then(() => onSelect(s.id), () => undefined); } })),
  ];
  const openFor = (s: SheetMeta, x: number, y: number) => {
    const extra = hiddenEntries();
    const more = extraEntries?.() ?? [];
    setMenu({
      x, y, label: t("ctx.tab"),
      entries: [
        ...entriesFor(s),
        ...(extra.length ? [{ kind: "sep", id: "sep2" } as MenuEntry, ...extra] : []),
        ...(more.length ? [{ kind: "sep", id: "sep3" } as MenuEntry, ...more] : []),
      ],
    });
  };
  const cancelPress = () => { if (press.current !== null) { window.clearTimeout(press.current); press.current = null; } };

  return (
    <>
      <div role="tablist" aria-label={t("grid.sheetTabs")} className="sheet-tabs">
        {visible.map((s) => (
          <button key={s.id} type="button" role="tab" aria-selected={s.id === activeId}
            className={"sheet-tab" + (s.id === activeId ? " sheet-tab-active" : "")}
            data-sheet-id={s.id}
            onClick={() => onSelect(s.id)}
            onContextMenu={(e) => { e.preventDefault(); openFor(s, e.clientX, e.clientY); }}
            onPointerDown={(e) => {
              if (e.pointerType !== "touch") return;
              const r = e.currentTarget.getBoundingClientRect();
              cancelPress();
              press.current = window.setTimeout(() => { press.current = null; openFor(s, r.left + r.width / 2, r.top); }, 550);
            }}
            onPointerUp={cancelPress} onPointerCancel={cancelPress} onPointerMove={cancelPress}>
            <bdi>{s.name}</bdi>
          </button>
        ))}
        <Button size="sm" icon aria-label={t("sheet.add")} title={t("sheet.add")} onClick={add}>+</Button>
      </div>
      {menu ? <ContextMenu x={menu.x} y={menu.y} label={menu.label} entries={menu.entries} onClose={() => setMenu(null)} /> : null}
      {dialog?.kind === "rename" ? (
        <PanelModal label={t("sheet.renameTitle")} onClose={() => setDialog(null)}>
          <SheetNamePanel current={dialog.sheet.name} onClose={() => setDialog(null)}
            onApply={(name) => run({ op: "rename", sheet_id: dialog.sheet.id, name }).then(() => undefined)} />
        </PanelModal>
      ) : null}
      {dialog?.kind === "copy" ? (
        <PanelModal label={t("sheet.copyTitle")} onClose={() => setDialog(null)}>
          <SheetNamePanel copy current={copyName(dialog.sheet.name)} onClose={() => setDialog(null)}
            onApply={(name) => run({ op: "copy", sheet_id: dialog.sheet.id, name }).then((id) => { if (id) onSelect(id); })} />
        </PanelModal>
      ) : null}
      {dialog?.kind === "delete" ? (
        <PanelModal label={t("sheet.deleteTitle")} onClose={() => setDialog(null)}>
          <SheetDeletePanel name={dialog.sheet.name} onClose={() => setDialog(null)}
            onApply={() => run({ op: "delete", sheet_id: dialog.sheet.id }).then(() => undefined)} />
        </PanelModal>
      ) : null}
    </>
  );
}
