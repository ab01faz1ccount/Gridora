// Format toolbar: bold/italic/underline/strikethrough, font, size, colours, alignment, wrap and number format for the
// selected cells. It shows the look of the active cell; every button sends one change (one undo step).
import { Icon } from "@/components/Icon";
import type { FormatChange, StyleInfo } from "@contracts";
import { useState } from "react";
import { Button } from "@/components/Button";
import { useT } from "@/i18n";
import { AUTO_FUNCTIONS, type AutoFunction } from "./autoSum";
import { ColorPicker } from "./ColorPicker";

/** A short list of fonts that exist on most computers, plus the one the app ships (Vazirmatn). */
export const FONTS = ["Vazirmatn", "Tahoma", "Calibri", "Arial", "Times New Roman", "Courier New"];
export const SIZES = [8, 9, 10, 11, 12, 14, 16, 18, 20, 24, 28, 36];
export const NUMBER_FORMATS = [
  ["", "format.nf.general"], ["0", "format.nf.integer"], ["0.00", "format.nf.decimal"], ["#,##0", "format.nf.thousands"],
  ["#,##0.00", "format.nf.thousandsDecimal"], ["0%", "format.nf.percent"], ["0.00%", "format.nf.percent2"],
  ["0.00E+00", "format.nf.scientific"], ["yyyy-mm-dd", "format.nf.date"], ["@", "format.nf.text"],
] as const;

/** A number format made only of date letters and separators (yyyy-mm-dd, dd/mm/yyyy ...): applying it also turns date-like text into dates. */
export const isDateCode = (code: string | null | undefined): boolean => Boolean(code) && /^[ymd][ymd/.\- ]*$/i.test(code ?? "") && /[ymd]{2}/i.test(code ?? "");

const ALIGN_KEY = { left: "format.align.left", center: "format.align.center", right: "format.align.right" } as const;

export function FormatBar({ look, onChange, onAuto, onMerge, disabled }: {
  look: StyleInfo | undefined; onChange: (change: FormatChange) => void; onAuto?: (fn: AutoFunction) => void;
  onMerge?: () => void; disabled?: boolean;
}) {
  const t = useT();
  const font = look?.font_name ?? "";
  const nf = look?.number_format ?? "";
  const known = NUMBER_FORMATS.some(([c]) => (c as string) === nf);
  const [customOpen, setCustomOpen] = useState(false);
  const showCode = customOpen || !known;
  const applyCode = (raw: string) => {
    const code = raw.trim();
    if (code && code !== nf) onChange({ number_format: code });
  };
  return (
    <div className="wbs-format" role="toolbar" aria-label={t("format.label")}>
      {onAuto ? (
        <select aria-label={t("auto.label")} title={t("auto.label")} value="" disabled={disabled} className="wbs-auto"
          onChange={(e) => e.target.value && onAuto(e.target.value as AutoFunction)}>
          <option value="">{t("auto.pick")}</option>
          {AUTO_FUNCTIONS.map((f) => <option key={f} value={f}>{t(`auto.${f}` as "auto.SUM")}</option>)}
        </select>
      ) : null}
      <select aria-label={t("format.font")} value={font} disabled={disabled}
        onChange={(e) => onChange({ font_name: e.target.value || null })}>
        <option value="">{t("format.fontDefault")}</option>
        {FONTS.includes(font) || !font ? null : <option value={font}>{font}</option>}
        {FONTS.map((f) => <option key={f} value={f} style={{ fontFamily: f }}>{f}</option>)}
      </select>
      <select aria-label={t("format.size")} value={look?.font_size ?? ""} disabled={disabled}
        onChange={(e) => onChange({ font_size: e.target.value ? Number(e.target.value) : null })}>
        <option value="">{t("format.sizeDefault")}</option>
        {look?.font_size && !SIZES.includes(look.font_size) ? <option value={look.font_size}>{look.font_size}</option> : null}
        {SIZES.map((s) => <option key={s} value={s}>{s}</option>)}
      </select>
      <Button onClick={() => onChange({ bold: !look?.bold })} aria-pressed={look?.bold ?? false} aria-label={t("format.bold")}
        title={t("format.bold")} disabled={disabled}><b>{t("format.glyph.bold")}</b></Button>
      <Button onClick={() => onChange({ italic: !look?.italic })} aria-pressed={look?.italic ?? false} aria-label={t("format.italic")}
        title={t("format.italic")} disabled={disabled}><i>{t("format.glyph.italic")}</i></Button>
      <Button onClick={() => onChange({ underline: !look?.underline })} aria-pressed={look?.underline ?? false}
        aria-label={t("format.underline")} title={t("format.underline")} disabled={disabled}><u>{t("format.glyph.underline")}</u></Button>
      <Button onClick={() => onChange({ strike: !look?.strike })} aria-pressed={look?.strike ?? false}
        aria-label={t("format.strike")} title={t("format.strike")} disabled={disabled}><s>{t("format.glyph.strike")}</s></Button>
      <ColorPicker label={t("format.textColor")} initial="#000000" disabled={disabled} onPick={(hex) => onChange({ font_color: hex })} />
      <ColorPicker label={t("format.fillColor")} initial="#FFE066" disabled={disabled} onPick={(hex) => onChange({ fill_color: hex })} />
      <Button onClick={() => onChange({ fill_color: null, font_color: null })} aria-label={t("format.noColors")}
        title={t("format.noColors")} disabled={disabled}><Icon name="noFill" /></Button>
      {(["left", "center", "right"] as const).map((a) => (
        <Button key={a} onClick={() => onChange({ halign: look?.halign === a ? null : a })} aria-pressed={look?.halign === a}
          aria-label={t(ALIGN_KEY[a])} title={t(ALIGN_KEY[a])} disabled={disabled}>
          <Icon name={a === "left" ? "alignLeft" : a === "center" ? "alignCenter" : "alignRight"} />
        </Button>
      ))}
      <Button onClick={() => onChange({ wrap: !look?.wrap })} aria-pressed={look?.wrap ?? false} aria-label={t("format.wrap")}
        title={t("format.wrap")} disabled={disabled}><Icon name="wrap" /></Button>
      {onMerge ? (
        <Button onClick={onMerge} aria-label={t("format.merge")} title={t("format.merge")} disabled={disabled}><Icon name="merge" /></Button>
      ) : null}
      <select aria-label={t("format.numberFormat")} value={showCode ? "custom" : nf} disabled={disabled}
        onChange={(e) => {
          if (e.target.value === "custom") return setCustomOpen(true);
          setCustomOpen(false);
          onChange({ number_format: e.target.value || null });
        }}>
        {NUMBER_FORMATS.map(([code, key]) => <option key={code} value={code}>{t(key)}</option>)}
        <option value="custom">{t("format.nf.custom")}</option>
      </select>
      {showCode ? (
        <input key={nf} className="wbs-nfcode" dir="ltr" maxLength={200} disabled={disabled} defaultValue={known ? "" : nf}
          aria-label={t("format.nf.customCode")} title={t("format.nf.customHelp")} placeholder={'0.00 "ریال"'}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              applyCode(e.currentTarget.value);
            }
          }}
          onBlur={(e) => applyCode(e.currentTarget.value)} />
      ) : null}
    </div>
  );
}
