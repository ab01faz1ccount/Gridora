import { useRef, type KeyboardEvent } from "react";
import { Button } from "@/components/Button";
import { ICONS } from "@/components/icons";
import { useT } from "@/i18n";
import { AREAS, AREA_KEYS, TASK_ICONS, type AreaKey, type TaskKey } from "./areas";

export interface AreaTask {
  label: string;
  onClick: () => void;
  pressed?: boolean;
  disabled?: boolean;
  title?: string;
}

/**
 * Five areas as tabs (Data, Analyze, Format, Review, Share) and, under the chosen one, the tasks that belong to it.
 * The Format area shows the format bar instead (passed as children). Arrow keys move between the tabs.
 */
export function AreaBar({ area, onArea, tasks, children }: {
  area: AreaKey;
  onArea: (a: AreaKey) => void;
  tasks: Partial<Record<TaskKey, AreaTask>>;
  children?: React.ReactNode;
}) {
  const t = useT();
  const tabs = useRef<Record<string, HTMLButtonElement | null>>({});
  const move = (e: KeyboardEvent, i: number) => {
    // ArrowRight / ArrowLeft mean "to the right / left on screen", which is the other way round in a right-to-left page
    const rtl = getComputedStyle(e.currentTarget).direction === "rtl";
    const step = e.key === "ArrowRight" ? (rtl ? -1 : 1) : e.key === "ArrowLeft" ? (rtl ? 1 : -1) : 0;
    const n = AREA_KEYS.length;
    const j = e.key === "Home" ? 0 : e.key === "End" ? n - 1 : step !== 0 ? (i + step + n) % n : -1;
    if (j < 0) return;
    const target = AREA_KEYS[j];
    if (!target) return;
    e.preventDefault();
    onArea(target);
    tabs.current[target]?.focus();
  };
  return (
    <div className="wbs-areas">
      <div role="tablist" aria-label={t("area.label")} className="wbs-area-tabs">
        {AREA_KEYS.map((k, i) => (
          <button key={k} ref={(el) => { tabs.current[k] = el; }} type="button" role="tab" id={`area-tab-${k}`}
            aria-selected={area === k} aria-controls="area-panel" tabIndex={area === k ? 0 : -1}
            className={"wbs-area-tab" + (area === k ? " wbs-area-tab-active" : "")}
            onClick={() => onArea(k)} onKeyDown={(e) => move(e, i)}>
            {t(`area.${k}`)}
          </button>
        ))}
      </div>
      <div id="area-panel" role="tabpanel" aria-labelledby={`area-tab-${area}`} className="wbs-area-body">
        {area === "format" ? children : null}
        {AREAS[area].length > 0 ? (
          <div className="wbs-area-tasks" role="toolbar" aria-label={t(`area.${area}`)}>
            {AREAS[area].flatMap((k) => {
              const task = tasks[k];
              return task ? [(
                <Button key={k} onClick={task.onClick} aria-pressed={task.pressed} disabled={task.disabled}
                  title={task.title ?? task.label}>
                  <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" focusable="false" className="wbs-area-icon">
                    <path d={ICONS[TASK_ICONS[k]]} />
                  </svg>
                  {task.label}
                </Button>
              )] : [];
            })}
          </div>
        ) : null}
      </div>
    </div>
  );
}
