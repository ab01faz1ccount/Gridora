import { useState } from "react";
import { Button } from "@/components/Button";
import { Badge, Banner, EmptyState, Skeleton, Spinner } from "@/components/Feedback";
import { TextField } from "@/components/TextField";
import { useT } from "@/i18n";
import { useUi } from "@/state/ui";

const SWATCHES = ["--bg", "--surface", "--surface-2", "--text", "--muted", "--border", "--hi", "--lime", "--ok", "--info", "--warn", "--bad"];
const KEYS = { cut: "Ctrl+X", copy: "Ctrl+C", paste: "Ctrl+V" };
const SIZES = ["--fs-xs", "--fs-sm", "--fs-md", "--fs-lg", "--fs-xl", "--fs-2xl"];

/** A page of every basic building block, so colour, size and state can be checked in one place (light, dark, RTL). */
export function DesignPage() {
  const t = useT();
  const push = useUi((s) => s.pushToast);
  const [tab, setTab] = useState(0);
  const tabs = [t("design.buttons"), t("design.fields"), t("design.status")];
  return (
    <div className="stack design" data-testid="design-page">
      <h1>{t("design.title")}</h1>
      <p className="muted">{t("design.intro")}</p>

      <section className="stack card">
        <h2>{t("design.colors")}</h2>
        <div className="row">
          {SWATCHES.map((v) => (
            <span key={v} className="design-swatch" style={{ background: `var(${v})` }} title={v} />
          ))}
        </div>
      </section>

      <section className="stack card">
        <h2>{t("design.type")}</h2>
        {SIZES.map((v) => (
          <span key={v} style={{ fontSize: `var(${v})` }}>{t("design.sample")}</span>
        ))}
      </section>

      <section className="stack card">
        <h2>{t("design.buttons")}</h2>
        <div className="row">
          <Button variant="primary">{t("design.primary")}</Button>
          <Button>{t("design.secondary")}</Button>
          <Button variant="ghost">{t("design.ghost")}</Button>
          <Button variant="danger">{t("design.danger")}</Button>
          <Button disabled>{t("design.disabled")}</Button>
        </div>
        <div className="row">
          <Button size="sm">{t("design.small")}</Button>
          <Button>{t("design.secondary")}</Button>
          <Button size="lg" variant="primary">{t("design.large")}</Button>
        </div>
      </section>

      <section className="stack card">
        <h2>{t("design.fields")}</h2>
        <TextField label={t("design.fieldLabel")} defaultValue="sales.xlsx" />
        <TextField label={t("design.fieldLabel")} defaultValue="sales.xlsx" error={t("design.fieldError")} />
      </section>

      <section className="stack card">
        <h2>{t("design.status")}</h2>
        <div className="row">
          <Badge tone="ok">{t("design.ok")}</Badge>
          <Badge tone="info">{t("design.info")}</Badge>
          <Badge tone="warn">{t("design.warn")}</Badge>
          <Badge tone="bad">{t("design.bad")}</Badge>
        </div>
        <Banner tone="ok" title={t("design.ok")}>{t("design.bannerBody")}</Banner>
        <Banner tone="info" title={t("design.info")}>{t("design.bannerBody")}</Banner>
        <Banner tone="warn" title={t("design.warn")}>{t("design.bannerBody")}</Banner>
        <Banner tone="bad" title={t("design.bad")}>{t("design.bannerBody")}</Banner>
        <div className="row">
          <Button size="sm" onClick={() => push("success", t("design.ok"))}>{t("design.toastOk")}</Button>
          <Button size="sm" onClick={() => push("error", t("design.bad"))}>{t("design.toastErr")}</Button>
        </div>
      </section>

      <section className="stack card">
        <h2>{t("design.tabs")}</h2>
        <div className="tabs" role="tablist">
          {tabs.map((label, i) => (
            <button key={label} type="button" role="tab" className="tab" aria-selected={tab === i} onClick={() => setTab(i)}>
              {label}
            </button>
          ))}
        </div>
      </section>

      <section className="stack card">
        <h2>{t("design.menu")}</h2>
        <div className="menu-list" role="menu" style={{ position: "static" }}>
          <div className="menu-heading">{t("design.menuGroup")}</div>
          <button type="button" role="menuitem" className="menu-item">
            <span className="menu-item-label">{t("design.menuCut")}</span><span className="kbd">{KEYS.cut}</span>
          </button>
          <button type="button" role="menuitem" className="menu-item">
            <span className="menu-item-label">{t("design.menuCopy")}</span><span className="kbd">{KEYS.copy}</span>
          </button>
          <button type="button" role="menuitem" className="menu-item">
            <span className="menu-item-label">{t("design.menuPaste")}</span><span className="kbd">{KEYS.paste}</span>
          </button>
          <hr className="menu-sep" />
          <button type="button" role="menuitem" className="menu-item" disabled>
            <span className="menu-item-label">{t("design.menuDelete")}</span>
          </button>
        </div>
      </section>

      <section className="stack card">
        <h2>{t("design.empty")}</h2>
        <EmptyState title={t("design.emptyTitle")} hint={t("design.emptyHint")} action={<Button variant="primary">{t("design.primary")}</Button>} />
        <div className="row">
          <Spinner label={t("common.loading")} />
          <Skeleton inline="180px" />
          <Skeleton inline="120px" />
        </div>
      </section>
    </div>
  );
}
