import type { ReactNode } from "react";
import { Icon } from "./Icon";
import type { IconName } from "./icons";

export type Tone = "ok" | "info" | "warn" | "bad";

export function Badge({ tone = "info", children }: { tone?: Tone; children: ReactNode }) {
  return <span className={`badge badge-${tone}`}>{children}</span>;
}

/** An inline message that stays on the page (errors and warnings use role=alert, the rest role=status). */
export function Banner({ tone = "info", title, children, action }: {
  tone?: Tone; title?: string; children?: ReactNode; action?: ReactNode;
}) {
  return (
    <div className={`banner banner-${tone}`} role={tone === "bad" || tone === "warn" ? "alert" : "status"}>
      <div className="banner-body">
        {title ? <strong className="banner-title">{title}</strong> : null}
        {children ? <span>{children}</span> : null}
      </div>
      {action}
    </div>
  );
}

export function EmptyState({ icon = "tables", title, hint, action }: {
  icon?: IconName; title: string; hint?: string; action?: ReactNode;
}) {
  return (
    <div className="empty-state card">
      <Icon name={icon} className="empty-state-icon" />
      <span className="empty-state-title">{title}</span>
      {hint ? <span className="muted">{hint}</span> : null}
      {action}
    </div>
  );
}

export function Spinner({ label }: { label: string }) {
  return <span className="spinner" role="status" aria-label={label} />;
}

export function Skeleton({ inline = "100%", block = "1em" }: { inline?: string; block?: string }) {
  return <span className="skeleton" style={{ inlineSize: inline, blockSize: block }} aria-hidden="true" />;
}
