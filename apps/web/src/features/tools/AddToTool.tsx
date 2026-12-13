// "Add to a new tool" under an operation form: the person says which values to ask for every time.
import { useState } from "react";
import { Button } from "@/components/Button";
import { useT } from "@/i18n";
import { useUi } from "@/state/ui";
import { draftInputs, leafLabel, leafValue, leaves, makeStep, useToolDraft, type Ask, type Json } from "./toolDraft";

export function AddToTool({ type, schemaVersion, label, params, columns, catalog }: {
  type: string; schemaVersion: number; label: string; params: Json; columns: readonly string[];
  /** the operation catalog (plain-language names of the values); without it the technical names show */
  catalog?: Readonly<Record<string, string>>;
}) {
  const t = useT();
  const push = useUi((s) => s.pushToast);
  const draft = useToolDraft();
  const [open, setOpen] = useState(false);
  const [asked, setAsked] = useState<Record<string, string>>({}); // path -> label ("" = not asked)
  const [on, setOn] = useState<Record<string, boolean>>({});
  const found = leaves(params, columns);
  const key = (p: (string | number)[]) => p.join("/");
  const shown = (p: (string | number)[]) => leafLabel(catalog ?? {}, type, p);
  const words = { yes: t("common.yes"), no: t("common.no") };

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
              <span><bdi>{shown(l.path)}</bdi>: <bdi>{leafValue(catalog ?? {}, type, l.path, l.value, words)}</bdi></span>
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
