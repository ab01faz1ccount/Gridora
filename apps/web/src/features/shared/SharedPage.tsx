/** A workbook opened from a share link: read only, no sign-in, no editing, no other pages. */
import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { getShared } from "@/api/panels";
import { Grid } from "@/grid/Grid";
import { sheetDataSourceAt } from "@/grid/datasource";
import { useT } from "@/i18n";

export function SharedPage({ token }: { token: string }) {
  const t = useT();
  const wb = useQuery({ queryKey: ["shared", token], queryFn: () => getShared(token), retry: false, staleTime: 60_000 });
  const [sheetId, setSheetId] = useState<string | null>(null);
  const visible = useMemo(() => (wb.data?.sheets ?? []).filter((s) => s.visible === "visible"), [wb.data]);
  const sheet = visible.find((s) => s.id === sheetId) ?? visible[0];
  const source = useMemo(
    () => (sheet ? sheetDataSourceAt(`/shared/${token}`, sheet.id, sheet.row_count, sheet.col_count) : null),
    [token, sheet],
  );
  if (wb.isPending) return <p className="content">{t("common.loading")}</p>;
  if (wb.isError || !sheet || !source) {
    return (
      <main className="content" role="alert">
        <h1>{t("shared.unavailableTitle")}</h1>
        <p>{t("shared.unavailable")}</p>
      </main>
    );
  }
  return (
    <main className="wbs shared" aria-label={wb.data.name}>
      <header className="wbs-top">
        <h1 className="shared-title"><bdi>{wb.data.name}</bdi></h1>
        <span className="muted shared-badge">{t("shared.readOnly")}</span>
      </header>
      <div className="wbs-grid gv-host">
        <Grid key={sheet.id} source={source} rtl={sheet.rtl} frozen={sheet.frozen} label={sheet.name} />
      </div>
      <footer className="wbs-bottom">
        <div role="tablist" aria-label={t("grid.sheetTabs")} className="sheet-tabs">
          {visible.map((s) => (
            <button key={s.id} type="button" role="tab" aria-selected={s.id === sheet.id}
              className={"sheet-tab" + (s.id === sheet.id ? " sheet-tab-active" : "")}
              onClick={() => setSheetId(s.id)}>
              <bdi>{s.name}</bdi>
            </button>
          ))}
        </div>
      </footer>
    </main>
  );
}
