// Insert a shape or a picture: the button puts it at the selected cell; it is then dragged and resized on the sheet.
import { useRef, useState } from "react";
import { Button } from "@/components/Button";
import { useT } from "@/i18n";
import { useUi } from "@/state/ui";
import { preparePicture } from "./picture";
import { newShape, type Shape, type ShapeKind } from "./shapeApi";

interface Props {
  at: { r: number; c: number };
  shapes: Shape[];
  save: (next: Shape[]) => Promise<void>;
  onAdded: (id: string) => void;
  onClose: () => void;
}

const KINDS: ShapeKind[] = ["rect", "ellipse", "line", "arrow"];

export function ShapesPanel({ at, shapes, save, onAdded, onClose }: Props) {
  const t = useT();
  const push = useUi((s) => s.pushToast);
  const file = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);

  const add = (s: Shape) => {
    void save([...shapes, s]);
    onAdded(s.id);
    push("info", t("shapes.added"));
    onClose();
  };
  const pick = async (f: File | undefined) => {
    if (!f) return;
    setBusy(true);
    try {
      const p = await preparePicture(f);
      if (!p) { push("error", t("shapes.badPicture")); return; }
      add(newShape("picture", at.r, at.c, p.data, { w: Math.min(p.w, 360), h: Math.round((Math.min(p.w, 360) * p.h) / p.w) }));
    } catch {
      push("error", t("shapes.badPicture"));
    } finally {
      setBusy(false);
      if (file.current) file.current.value = "";
    }
  };
  return (
    <section className="panel" aria-labelledby="shapes-title">
      <header className="panel-head">
        <h2 id="shapes-title">{t("shapes.title")}</h2>
        <Button onClick={onClose} aria-label={t("shell.panelClose")}>{t("shell.panelClose")}</Button>
      </header>
      <p className="muted">{t("shapes.help")}</p>
      <div className="op-row">
        {KINDS.map((k) => (
          <Button key={k} onClick={() => add(newShape(k, at.r, at.c))}>{t(`shapes.kind.${k}` as never)}</Button>
        ))}
      </div>
      <h3>{t("shapes.picture")}</h3>
      <p className="muted">{t("shapes.pictureNote")}</p>
      <input ref={file} data-testid="shape-file" type="file" accept="image/png,image/jpeg,image/gif,image/webp" hidden onChange={(e) => void pick(e.target.files?.[0])} />
      <div className="op-row">
        <Button variant="primary" disabled={busy} onClick={() => file.current?.click()}>{busy ? t("shapes.preparing") : t("shapes.choose")}</Button>
      </div>
    </section>
  );
}
