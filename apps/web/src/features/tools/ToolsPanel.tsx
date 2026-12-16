// Saved tools (docs/UX_SPEC.md F7): run a tool someone built from a pipeline on the selected range.
import { EmptyState } from "@/components/Feedback";
import type { SheetMeta, Tool } from "@contracts";
import { useQueryClient } from "@tanstack/react-query";
import { useState, useSyncExternalStore } from "react";
import { ApiError } from "@/api/client";
import { errorKey } from "@/api/errors";
import { createTool, deleteTool, useTools } from "@/api/panels";
import { Button } from "@/components/Button";
import { PanelModal } from "@/components/PanelModal";
import { HistoryList } from "@/features/workbook/HistoryPanel";
import type { WorkbookEditor } from "@/grid/editing";
import type { RangeBounds } from "@/grid/selection";
import { columnNames } from "@/features/operations/columns";
import { targetRange } from "@/features/operations/OperationPanel";
import { draftInputs, runValue, useToolDraft } from "./toolDraft";
import type { BlockCache } from "@/grid/block-cache";
import { useT } from "@/i18n";
import { useUi } from "@/state/ui";

export function ToolsPanel({ workbookId, sheet, bounds, editor, cache, onClose }: {
  workbookId: string; sheet: SheetMeta; bounds: RangeBounds; editor: WorkbookEditor; cache: BlockCache; onClose: () => void;
}) {
  const t = useT();
  const tools = useTools();
  const [open, setOpen] = useState<string>();
  const [usedOpen, setUsedOpen] = useState(false);
  const qc = useQueryClient();
  const used = (
    <div>
      <h2>{t("tools.usedTitle")}</h2>
      <HistoryList id={workbookId} limit={20} filter={(e) => e.label !== "history.cell_edit"} />
    </div>
  );
  return (
    <PanelModal label={t("tools.title")} belowLabel={t("tools.usedTitle")} onClose={onClose} below={usedOpen ? used : undefined}>
      <section className="panel" aria-labelledby="tools-title">
        <header className="panel-head">
          <h2 id="tools-title">{t("tools.title")}</h2>
          <Button onClick={onClose} aria-label={t("shell.panelClose")}>{t("shell.panelClose")}</Button>
        </header>
        <p className="muted">{t("tools.help")}</p>
        <DraftBox onSaved={() => void qc.invalidateQueries({ queryKey: ["tools"] })} />
        {tools.isError ? <p role="alert">{t("tools.loadError")}</p> : null}
        {tools.data?.length === 0 ? <EmptyState icon="tools" title={t("tools.none")} hint={t("empty.toolsHint")} /> : null}
        <ul className="op-list">
          {(tools.data ?? []).map((tool) => (
            <li key={tool.id} className="op-item">
              <button type="button" className="link-btn" aria-expanded={open === tool.id} onClick={() => setOpen(open === tool.id ? undefined : tool.id)}>
                <strong><bdi>{tool.name}</bdi></strong> <span className="muted">{tool.description}</span>
              </button>
              {open === tool.id ? (
                <RunTool tool={tool} workbookId={workbookId} sheet={sheet} bounds={bounds} editor={editor} cache={cache}
                  onDeleted={() => void qc.invalidateQueries({ queryKey: ["tools"] })} onDone={onClose} />
              ) : null}
            </li>
          ))}
        </ul>
        <div className="panel-actions">
          <Button onClick={() => setUsedOpen(!usedOpen)} aria-expanded={usedOpen}>{t("tools.used")}</Button>
        </div>
      </section>
    </PanelModal>
  );
}

function RunTool({ tool, workbookId, sheet, bounds, editor, cache, onDeleted, onDone }: {
  tool: Tool; workbookId: string; sheet: SheetMeta; bounds: RangeBounds; editor: WorkbookEditor; cache: BlockCache; onDeleted: () => void; onDone: () => void;
}) {
  const t = useT();
  const push = useUi((s) => s.pushToast);
  const [inputs, setInputs] = useState<Record<string, string>>({});
  const [running, setRunning] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const multi = bounds.r1 > bounds.r0 || bounds.c1 > bounds.c0;
  const range = targetRange(sheet, bounds);
  const version = useSyncExternalStore(cache.subscribe, cache.getVersion);
  // the columns of the range the tool will run on (the first row is taken as the header)
  const columns = (void version, columnNames(Math.min(range.c1 - range.c0 + 1, 200), true,
    (i) => cache.getCell(range.r0, range.c0 + i).cell));
  const missing = tool.inputs.some((i) => i.required && !(inputs[i.name] ?? "").trim());
  const run = () => {
    setRunning(true);
    setProblem(null);
    const area = { sheet_id: sheet.id, r0: range.r0, c0: range.c0, r1: range.r1, c1: range.c1 };
    const values = Object.fromEntries(
      tool.inputs.filter((i) => (inputs[i.name] ?? "").trim() !== "")
        .map((i) => [i.name, i.kind === "value" ? runValue(inputs[i.name] ?? "") : inputs[i.name]]),
    );
    editor.write(`/tools/${tool.id}/run`, (base_seq) => ({
      workbook_id: workbookId, target: { kind: "sheet_range", range: area }, inputs: values, base_seq, confirm_destructive: confirm,
    })).then(
      () => { push("info", t("tools.done", { name: tool.name })); onDone(); },
      (e: unknown) => {
        setRunning(false);
        if (e instanceof ApiError && e.details.some((d) => d.code === "operation.confirm_required")) setConfirm(true);
        else if (!(e instanceof ApiError && e.code === "version_conflict")) setProblem(t(errorKey(e)));
      },
    );
  };
  return (
    <form className="panel" onSubmit={(e) => { e.preventDefault(); run(); }}>
      <p className="muted">{multi ? t("tools.onSelection") : t("tools.onSheet")}</p>
      {tool.inputs.map((i) => (
        <label key={i.name} className="field">{i.label}{i.required ? " *" : ""}
          {i.kind === "column" ? (
            <select value={inputs[i.name] ?? ""} onChange={(e) => setInputs({ ...inputs, [i.name]: e.target.value })}>
              <option value="">{t("opPanel.choose")}</option>
              {columns.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          ) : (
            <input value={inputs[i.name] ?? ""} dir="auto" onChange={(e) => setInputs({ ...inputs, [i.name]: e.target.value })} />
          )}
        </label>
      ))}
      {confirm ? <p role="alert">{t("tools.confirm")}</p> : null}
      {problem ? <p role="alert">{problem}</p> : null}
      <div className="panel-actions">
        <Button type="submit" variant={confirm ? "danger" : "primary"} disabled={running || missing}>
          {running ? t("opPanel.applying") : confirm ? t("tools.runConfirm") : t("tools.run")}
        </Button>
        <Button variant="danger" onClick={() => tool.id && void deleteTool(tool.id).then(onDeleted)}>{t("tools.delete")}</Button>
      </div>
    </form>
  );
}

/** The tool being built from steps added in the task panel. */
function DraftBox({ onSaved }: { onSaved: () => void }) {
  const t = useT();
  const push = useUi((s) => s.pushToast);
  const draft = useToolDraft();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  if (draft.steps.length === 0) return null;
  const save = () => {
    setBusy(true);
    setProblem(null);
    createTool({
      name: name.trim(), description: description.trim(),
      pipeline: { name: name.trim(), input_kind: "sheet_range", steps: draft.steps.map((s) => s.step) },
      inputs: draftInputs(draft.steps),
    }).then(
      () => { push("info", t("toolBuilder.saved", { name: name.trim() })); draft.clear(); setName(""); setDescription(""); setBusy(false); onSaved(); },
      (e: unknown) => { setBusy(false); setProblem(t(errorKey(e))); },
    );
  };
  return (
    <form className="panel" onSubmit={(e) => { e.preventDefault(); save(); }}>
      <h3>{t("toolBuilder.draftTitle")}</h3>
      <p className="muted">{t("toolBuilder.draftHelp")}</p>
      <ol>
        {draft.steps.map((s, i) => (
          <li key={i}>
            <bdi>{s.step.label ?? s.step.type}</bdi>
            {s.inputs.length > 0 ? <span className="muted"> — {t("toolBuilder.asks", { list: s.inputs.map((x) => x.label).join("، ") })}</span> : null}
            {" "}<Button onClick={() => draft.remove(i)}>{t("toolBuilder.removeStep")}</Button>
          </li>
        ))}
      </ol>
      <label className="field">{t("toolBuilder.name")}
        <input value={name} dir="auto" maxLength={120} onChange={(e) => setName(e.target.value)} />
      </label>
      <label className="field">{t("toolBuilder.description")}
        <input value={description} dir="auto" maxLength={500} onChange={(e) => setDescription(e.target.value)} />
      </label>
      {problem ? <p role="alert">{problem}</p> : null}
      <div className="panel-actions">
        <Button type="submit" variant="primary" disabled={busy || !name.trim()}>{t("toolBuilder.save")}</Button>
        <Button onClick={() => draft.clear()}>{t("toolBuilder.discard")}</Button>
      </div>
    </form>
  );
}
