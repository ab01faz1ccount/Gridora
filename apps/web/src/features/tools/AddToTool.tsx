// "Add to a new tool" under an operation form: the person says which values to ask for every time.
import { useState } from "react";
import { Button } from "@/components/Button";
import { useT } from "@/i18n";
import { useUi } from "@/state/ui";
import { draftInputs, leaves, makeStep, useToolDraft, type Ask, type Json } from "./toolDraft";

export function AddToTool({ type, schemaVersion, label, params, columns }: {
  type: string; schemaVersion: number; label: string; params: Json; columns: readonly string[];
}) {
  const t = useT();
  const push = useUi((s) => s.pushToast);
  const draft = useToolDraft();
  const [open, setOpen] = useState(false);
  const [asked, setAsked] = useState<Record<string, string>>({}); // path -> label ("" = not asked)
  const [on, setOn] = useState<Record<string, boolean>>({});
  const found = leaves(params, columns);
  const key = (p: (string | number)[]) => p.join("/");
  const shown = (p: (string | number)[]) => p.filter((x) => typeof x === "string").join(" › ");

  const add = () => {
    const asks: Ask[] = found
      .filter((l) => on[key(l.path)])
      .map((l) => ({ path: l.path, kind: l.kind, label: asked[key(l.path)] ?? shown(l.path) }));
    draft.add(makeStep(type, schemaVersion, label, params,
      asks, new Set(draftInputs(draft.steps).map((i) => i.name))));
    push("info", t("toolBuilder.added"));
    setOpen(false);
    setOn({});
    setAsked({});
  };

  if (!open) return <Button onClick={() => setOpen(true)}>{t("toolBuilder.add")}</Button>;
  return (
    <fieldset className="opf-group">
      <legend>{t("toolBuilder.addTitle")}</legend>
      <p className="muted">{t("toolBuilder.addHelp")}</p>
      {found.map((l) => {
        const k = key(l.path);
        return (
          <div key={k} className="opf-item">
            <label className="opf-check">
              <input type="checkbox" checked={on[k] ?? false} onChange={(e) => setOn({ ...on, [k]: e.target.checked })} />
              <span><bdi>{shown(l.path)}</bdi>: <bdi>{String(l.value)}</bdi></span>
            </label>
            {on[k] ? (
              <label className="field">{t("toolBuilder.askLabel")}
                <input dir="auto" value={asked[k] ?? shown(l.path)} onChange={(e) => setAsked({ ...asked, [k]: e.target.value })} />
              </label>
            ) : null}
          </div>
        );
      })}
      <div className="panel-actions">
        <Button variant="primary" onClick={add}>{t("toolBuilder.confirmAdd")}</Button>
        <Button onClick={() => setOpen(false)}>{t("common.cancel")}</Button>
      </div>
    </fieldset>
  );
}
