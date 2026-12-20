// Pick the column for a new slicer from the header names of the filtered table.
import { Button } from "@/components/Button";
import { columnLetters } from "@/grid/geometry";
import { useT } from "@/i18n";

interface Props {
  c0: number;
  c1: number;
  nameOf: (c: number) => string;
  taken: number[];
  onPick: (c: number) => void;
  onClose: () => void;
  timeline?: boolean;
}

export function SlicerPanel({ c0, c1, nameOf, taken, onPick, onClose, timeline }: Props) {
  const t = useT();
  const cols = Array.from({ length: Math.min(c1 - c0 + 1, 60) }, (_, i) => c0 + i);
  return (
    <section className="panel" aria-labelledby="slicer-title">
      <header className="panel-head">
        <h2 id="slicer-title">{t(timeline ? "timeline.title" : "slicer.title")}</h2>
        <Button onClick={onClose} aria-label={t("shell.panelClose")}>{t("shell.panelClose")}</Button>
      </header>
      <p className="muted">{t(timeline ? "timeline.help" : "slicer.help")}</p>
      <ul className="plain-list">
        {cols.map((c) => (
          <li key={c}>
            <Button disabled={taken.includes(c)} onClick={() => onPick(c)}>{nameOf(c) || columnLetters(c)}</Button>
          </li>
        ))}
      </ul>
    </section>
  );
}
