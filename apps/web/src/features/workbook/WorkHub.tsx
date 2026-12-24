import { Icon } from "@/components/Icon";
import { useMemo, useRef, useState, type KeyboardEvent } from "react";
import { useOperationCatalog, useOperationDescriptors } from "@/api/operations";
import { ICONS } from "@/components/icons";
import { PanelModal } from "@/components/PanelModal";
import { useT, type MessageKey } from "@/i18n";
import { listable, normalizeText, opEntries, searchOps, type OpEntry } from "@/features/operations/searchOps";
import { usePrefs } from "@/state/prefs";

import { searchFunctions } from "@/features/functions/catalog";
import { AREAS, AREA_KEYS, OPERATION_TASKS, TASK_ICONS, type AreaTask, type TaskKey } from "./areas";

const OP_ICONS: Record<string, keyof typeof ICONS> = {
  analyze: "opAnalyze", calculate: "opCalculate", clean: "opClean", combine: "opCombine", dates: "opDates", order: "opOrder", reshape: "opReshape", select: "opSelect",
};

interface Item {
  id: string;
  label: string;
  description: string;
  icon: keyof typeof ICONS;
  run: () => void;
  pressed?: boolean;
  disabled?: boolean;
  destructive?: boolean;
}

/**
 * "Work with data": the one place every task is reached from. A search box on top; below it the data operations
 * (from the operation catalog) and the other tasks, grouped under plain headings. Typing filters both lists.
 * Arrow keys move through the rows, Enter runs the highlighted one, Esc closes.
 */
export function WorkHub({ tasks, onOperation, onFunction, onClose }: {
  tasks: Partial<Record<TaskKey, AreaTask>>;
  onOperation: (type: string) => void;
  onFunction: (id: string) => void;
  onClose: () => void;
}) {
  const t = useT();
  const locale = usePrefs((s) => s.locale);
  const descriptors = useOperationDescriptors();
  const catalog = useOperationCatalog(locale);
  const [query, setQuery] = useState("");
  const list = useRef<HTMLDivElement>(null);

  const ops: OpEntry[] = useMemo(
    () => descriptors.data && catalog.data
      ? listable(opEntries(descriptors.data.filter((d) => d.targets.includes("sheet_range")), catalog.data)) : [],
    [descriptors.data, catalog.data],
  );
  const q = normalizeText(query);
  const shownOps = q ? searchOps(ops, query) : ops;

  // pivot and group are operations; if the catalog did not load they stay reachable as plain tasks
  const OP_OF: Partial<Record<TaskKey, string>> = { pivot: "pivot", group: "group_aggregate" };
  const groups = AREA_KEYS.map((area) => ({
    key: area,
    items: AREAS[area].flatMap((k): Item[] => {
      const task = tasks[k];
      if (!task || k === "operations") return [];
      if (OPERATION_TASKS.includes(k) && ops.some((o) => o.type === OP_OF[k])) return [];
      const description = t(`hub.desc.${k}` as MessageKey);
      const hay = normalizeText(`${task.label} ${description}`);
      if (q && !q.split(" ").every((w) => hay.includes(w))) return [];
      return [{ id: `task-${k}`, label: task.label, description, icon: TASK_ICONS[k], run: task.onClick, pressed: task.pressed, disabled: task.disabled }];
    }),
  })).filter((g) => g.items.length > 0);

  // operations grouped by their catalog category, in catalog order
  const opGroups = useMemo(() => {
    const m = new Map<string, OpEntry[]>();
    for (const e of shownOps) m.set(e.category, [...(m.get(e.category) ?? []), e]);
    return [...m.entries()];
  }, [shownOps]);

  const fns = q ? searchFunctions(query, 6) : [];
  const total = fns.length + shownOps.length + groups.reduce((n, g) => n + g.items.length, 0);

  const move = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    const rows = Array.from(list.current?.querySelectorAll<HTMLElement>("[data-hub-item]:not(:disabled)") ?? []);
    if (rows.length === 0) return;
    e.preventDefault();
    const i = rows.indexOf(document.activeElement as HTMLElement);
    const next = e.key === "ArrowDown" ? (i + 1) % rows.length : (i - 1 + rows.length) % rows.length;
    rows[i < 0 && e.key === "ArrowUp" ? rows.length - 1 : next]?.focus();
  };
  const firstEnter = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter" && !e.nativeEvent.isComposing) {
      e.preventDefault();
      list.current?.querySelector<HTMLElement>("[data-hub-item]:not(:disabled)")?.click();
    }
  };

  const row = (it: Item) => (
    <button key={it.id} type="button" className="hub-item" data-hub-item disabled={it.disabled} aria-pressed={it.pressed}
      onClick={() => { onClose(); it.run(); }}>
      <Icon name={it.icon} className="hub-icon" />
      <span className="hub-text">
        <span className="hub-label">{it.label}</span>{" "}
        <span className="hub-desc">{it.description}</span>
      </span>
      {it.destructive ? <span className="op-tag">{t("opPanel.destructive")}</span> : null}
    </button>
  );

  return (
    <PanelModal label={t("hub.title")} onClose={onClose}>
      <div className="hub" onKeyDown={move}>
        <div className="hub-search">
          <Icon name="search" className="hub-icon" />
          <input data-autofocus type="search" value={query} onChange={(e) => setQuery(e.target.value)} onKeyDown={firstEnter}
            placeholder={t("hub.search")} aria-label={t("hub.search")} />
        </div>
        <div ref={list} className="hub-list" aria-live="polite">
          {fns.length > 0 ? (
            <section className="hub-group" aria-label={t("hub.functions")}>
              <h3 className="hub-heading">{t("hub.functions")}</h3>
              {fns.map((f) => row({ id: `fn-${f.id}`, label: locale === "fa" ? f.fa : f.en, description: locale === "fa" ? f.sum : f.sum_en, icon: "fx", run: () => onFunction(f.id) }))}
            </section>
          ) : null}
          {opGroups.map(([category, entries]) => (
            <section key={category} className="hub-group" aria-label={category}>
              <h3 className="hub-heading">{category}</h3>
              {entries.map((e) => row({
                id: `op-${e.type}`, label: e.label, description: e.description, icon: OP_ICONS[e.descriptor.category] ?? "tools", run: () => onOperation(e.type), destructive: e.destructive,
              }))}
            </section>
          ))}
          {groups.map((g) => (
            <section key={g.key} className="hub-group" aria-label={t(`area.${g.key}`)}>
              <h3 className="hub-heading">{t(`area.${g.key}`)}</h3>
              {g.items.map(row)}
            </section>
          ))}
          {total === 0 ? <p className="muted hub-none">{t("hub.empty")}</p> : null}
        </div>
      </div>
    </PanelModal>
  );
}
