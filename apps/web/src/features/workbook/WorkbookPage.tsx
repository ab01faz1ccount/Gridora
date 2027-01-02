import type { CellEdit, ChartPlacement, ChartSpec, ExcelPivot, FormatChange, SheetMeta, StyleInfo } from "@contracts";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { api, ApiError } from "@/api/client";
import { errorKey } from "@/api/errors";
import { useWorkbook } from "@/api/hooks";
import { navigate } from "@/app/router";
import { Button } from "@/components/Button";
import { EmptySheetHint } from "./EmptySheetHint";
import { Icon } from "@/components/Icon";
import { PanelModal } from "@/components/PanelModal";
import { Grid, type GridContext, type GridHandle } from "@/grid/Grid";
import { sheetDataSource } from "@/grid/datasource";
import { WorkbookEditor } from "@/grid/editing";
import { editFor } from "@/grid/parseInput";
import { columnLetters } from "@/grid/geometry";
import { allBounds, boundsOf, single, type FillPlan, type RangeBounds, type Selection } from "@/grid/selection";
import { cellRaw, summarize } from "@/grid/summary";
import { CompatPanel } from "@/features/import/CompatPanel";
import { StyleStore } from "@/grid/styles";
import type { MessageKey } from "@/i18n";
import { ContextMenu, type MenuEntry } from "@/components/ContextMenu";
import { useOpLabels } from "@/features/operations/useOpLabels";
import { cellMenu, columnMenu, excelChartMenu, myChartMenu, rowMenu, sheetMenu, textBoxMenu } from "./contextMenus";
import { FileExtrasPanel } from "@/features/fileextras/FileExtrasPanel";
import { useFileExtras } from "@/features/fileextras/api";
import { ChartLayer } from "@/features/sheetobjects/ChartLayer";
import { PivotInfo } from "@/features/sheetobjects/PivotInfo";
import { rebuild } from "@/features/sheetobjects/pivot";
import { useSheetObjects } from "@/features/sheetobjects/api";
import { convertedSpec } from "@/features/sheetobjects/excelChart";
import { createChart, updateChart, useCharts } from "@/api/panels";
import { hiddenIds, hideId } from "@/features/sheetobjects/hidden";
import { WorkHub } from "./WorkHub";
import type { AreaTask, TaskKey } from "./areas";
import { FindBar } from "./FindBar";
import { SharePanel } from "@/features/shared/SharePanel";
import { BordersPanel } from "./BordersPanel";
import { SheetTabs } from "./SheetTabs";
import { wholeTableRef } from "@/features/operations/columns";
import { makeAssist } from "@/features/functions/autocomplete";
import { FunctionLibrary } from "@/features/functions/FunctionLibrary";
import { useMerges } from "./useMerges";
import { pxToPt, useRowHeights } from "./useRowHeights";
import { TextBoxLayer } from "@/features/textbox/TextBoxLayer";
import { fit, newBox, useTextBoxes } from "@/features/textbox/textBoxApi";
import { PriceDialog, type Pending } from "@/features/prices/PriceDialog";
import { PricePanel } from "@/features/prices/PricePanel";
import { isUrl, removePriceLink, usePriceLinks } from "@/features/prices/priceApi";
import { readSlicers, writeSlicers } from "@/features/slicer/slicerStore";
import { SlicerBar } from "@/features/slicer/SlicerBar";
import { TimelineBar } from "@/features/slicer/TimelineBar";
import { SlicerPanel } from "@/features/slicer/SlicerPanel";
import { TableStylePanel } from "@/features/tablestyle/TableStylePanel";
import { ShapesPanel } from "@/features/shapes/ShapesPanel";
import { ShapeLayer } from "@/features/shapes/ShapeLayer";
import { useShapes } from "@/features/shapes/shapeApi";
import { SparklinePanel } from "@/features/sparklines/SparklinePanel";
import { SparklineLayer } from "@/features/sparklines/SparklineLayer";
import { useSparklines } from "@/features/sparklines/sparkApi";
import { PivotPanel } from "@/features/pivotreport/PivotPanel";
import { loadFields, refreshPath, touches, usePivots, type Pivot, type RefreshAnswer } from "@/features/pivotreport/pivotApi";
import { GoalSeekPanel } from "@/features/goalseek/GoalSeekPanel";
import { PrintPanel } from "@/features/print/PrintPanel";
import { PickMenu } from "./PickMenu";
import { FilterMenu, type Criterion, type FilterSpec } from "./FilterMenu";
import { autoFormulas, occupiedTarget, type AutoFunction } from "./autoSum";
import { FormatBar, isDateCode } from "./FormatBar";
import { OperationPanel } from "@/features/operations/OperationPanel";
import { CondFormatPanel } from "@/features/condformat/CondFormatPanel";
import { useConditionalFormats, useConditionalLook } from "@/features/condformat/useCondFormat";
import { ValidationPanel } from "@/features/validation/ValidationPanel";
import { allowed, checkGlyph, checkRuleAt, listRuleAt, refusal } from "@/features/validation/rules";
import { useListOptions, useValidations } from "@/features/validation/useValidation";
import { ExplainPanel } from "@/features/explain/ExplainPanel";
import { SuggestionsPanel } from "@/features/suggestions/SuggestionsPanel";
import { useHealthCount } from "@/features/suggestions/useHealthCount";
import { ChartsPanel } from "@/features/charts/ChartsPanel";
import { ExportPanel } from "@/features/export/ExportPanel";
import { TablesPanel } from "@/features/tables/TablesPanel";
import { ToolsPanel } from "@/features/tools/ToolsPanel";
import { HistoryPanel } from "./HistoryPanel";
import { useT } from "@/i18n";
import { parseDateText } from "@/i18n/calendars";
import { formatNumber } from "@/i18n/format";
import { usePrefs } from "@/state/prefs";
import { useUi } from "@/state/ui";
import { PasteChoice } from "@/features/paste/PasteChoice";
import { isOwnCopy, lastCopy, readMode, rememberCopy, type PasteMode } from "@/features/paste/pasteMode";

/** The selected cells as an address: B2 or B2:C9. */
const rangeRef = (b: { r0: number; c0: number; r1: number; c1: number }): string =>
  `${columnLetters(b.c0)}${b.r0 + 1}` + (b.r0 === b.r1 && b.c0 === b.c1 ? "" : `:${columnLetters(b.c1)}${b.r1 + 1}`);

interface FilterState {
  filter: FilterSpec | null;
  hidden: [number, number][];
}

export function WorkbookPage({ id }: { id: string }) {
  const t = useT();
  const digits = usePrefs((s) => s.digits);
  const panel = useUi((s) => s.panel);
  const setPanel = useUi((s) => s.setPanel);
  const wb = useWorkbook(id);
  const qc = useQueryClient();
  // One editor per open workbook: it owns the per-sheet caches, the undo state and the request queue.
  const editor = useMemo(
    () =>
      new WorkbookEditor(id, () => {
        void qc.invalidateQueries({ queryKey: ["workbook", id] });
        void qc.invalidateQueries({ queryKey: ["history", id] });
      }),
    [id, qc],
  );
  useEffect(() => () => editor.dispose(), [editor]);
  useEffect(() => {
    editor.watchLists(() => {
      for (const list of ["shapes", "text-boxes", "sparklines", "pivots", "charts"]) void qc.invalidateQueries({ queryKey: [list, id] });
      void qc.invalidateQueries({ queryKey: ["chart-data"] });
    });
  }, [editor, id, qc]);
  // The calendar chosen in the header is also the one date functions (YEAR, MONTH, TEXT ...) use in this
  // workbook: keep the two the same, and reload the cells whose formulas depend on it.
  const calendar = usePrefs((s) => s.calendar);
  const workbookCalendar = wb.data?.calendar;
  useEffect(() => {
    if (!workbookCalendar || workbookCalendar === calendar) return;
    let live = true;
    api.put(`/workbooks/${id}/calendar`, { calendar })
      .then(() => {
        if (!live) return;
        editor.caches.refreshAll();
        void qc.invalidateQueries({ queryKey: ["workbook", id] });
      })
      .catch(() => undefined); // an engine without calendars: dates are still shown in the chosen calendar
    return () => {
      live = false;
    };
  }, [calendar, workbookCalendar, id, editor, qc]);
  const [sheetId, setSheetId] = useState<string | null>(null);
  const [pageMenu, setPageMenu] = useState<{ x: number; y: number; label: string; entries: MenuEntry[] } | null>(null);

  const visible: SheetMeta[] = useMemo(
    () => (wb.data?.sheets ?? []).filter((s) => s.visible === "visible"),
    [wb.data],
  );
  const sheet = visible.find((s) => s.id === sheetId) ?? visible[0];
  const jump = useUi((x) => x.jump);
  const extras = useFileExtras(id, Boolean(wb.data?.compat));
  if (jump && jump.sheetId !== sheet?.id && visible.some((v) => v.id === jump.sheetId)) setSheetId(jump.sheetId); // a "go there" from another sheet switches to it
  const source = useMemo(
    () => (sheet ? sheetDataSource(id, sheet.id, sheet.row_count, sheet.col_count) : null),
    [id, sheet],
  );

  if (wb.isPending) return <p>{t("workbook.loading")}</p>;
  if (wb.isError) {
    const notFound = wb.error instanceof ApiError && wb.error.code === "not_found";
    return (
      <div role="alert">
        <p>{notFound ? t("workbook.notFound") : t(errorKey(wb.error))}</p>
        <Button onClick={() => navigate("/home")}>{t("workbook.back")}</Button>
      </div>
    );
  }
  if (!sheet || !source) return <p>{t("workbook.noSheets")}</p>;

  const report = wb.data.compat;
  const wholeSheetEntries = (): MenuEntry[] => [
    ...(["find", "history", "print", "export", "share"] as const).map((k): MenuEntry => ({
      kind: "item", id: k, label: t(`shell.${k}` as MessageKey), onSelect: () => (k === "find" ? useUi.getState().setFind(true) : setPanel(k)),
    })),
    { kind: "sep", id: "sep" },
    { kind: "item", id: "hub", label: t("ctx.hub"), hint: "Ctrl+K", onSelect: () => useUi.getState().setHub(true) },
  ];
  const onSectionContext = (e: React.MouseEvent<HTMLElement>) => {
    const el = e.target as HTMLElement;
    if (e.defaultPrevented || el.closest("input,textarea,select,[role=dialog],[role=menu]")) return; // the grid and its boxes handled it, or typing keeps its own menu
    e.preventDefault();
    const entries = wholeSheetEntries();
    setPageMenu({ x: e.clientX, y: e.clientY, label: el.closest(".sheet-tab") ? t("ctx.tab") : t("ctx.empty"), entries });
  };
  return (
    <section className="wbs" aria-label={wb.data.name} onContextMenu={onSectionContext}>
      <WorkbookView key={`${id}:${sheet.id}`} name={wb.data.name} sheet={sheet} source={source} editor={editor}
        hasReport={Boolean(report)} workspaceId={wb.data.workspace_id} />
      {panel === "report" && report ? (
        <PanelModal label={t("shell.report")} onClose={() => setPanel(null)}>
          <CompatPanel report={report} onClose={() => setPanel(null)} />
        </PanelModal>
      ) : null}
      {panel === "fileextras" ? (
        <PanelModal label={t("fx.title")} onClose={() => setPanel(null)}>
          <FileExtrasPanel extras={extras} names={wb.data.defined_names ?? []} sheets={wb.data.sheets} report={report}
            onGo={(sid, r, c) => { setPanel(null); useUi.getState().setJump({ sheetId: sid, r, c }); }} onClose={() => setPanel(null)} />
        </PanelModal>
      ) : null}
      {panel === "history" ? (
        <PanelModal label={t("shell.history")} onClose={() => setPanel(null)}>
          <HistoryPanel id={id} onClose={() => setPanel(null)}
            onRestore={(versionId) => editor.write(`/documents/${id}/versions/${versionId}/restore`, (base_seq) => ({ base_seq }))
              .catch((e: unknown) => useUi.getState().pushToast("error", t(errorKey(e))))} />
        </PanelModal>
      ) : null}
      {pageMenu ? <ContextMenu x={pageMenu.x} y={pageMenu.y} label={pageMenu.label} entries={pageMenu.entries} onClose={() => setPageMenu(null)} /> : null}
      <footer className="wbs-bottom">
        <SheetTabs sheets={wb.data.sheets} activeId={sheet.id} editor={editor} onSelect={setSheetId} extraEntries={wholeSheetEntries} />
        <span className="muted">
          {t("workbook.dimensions", {
            rows: formatNumber(sheet.row_count, digits, 0),
            cols: formatNumber(sheet.col_count, digits, 0),
          })}
        </span>
      </footer>
    </section>
  );
}

/** Top bar, formula bar, grid and status bar of one sheet. */
function WorkbookView({
  name,
  sheet,
  source,
  editor,
  hasReport,
  workspaceId,
}: {
  name: string;
  sheet: SheetMeta;
  source: ReturnType<typeof sheetDataSource>;
  editor: WorkbookEditor;
  hasReport: boolean;
  workspaceId: string | undefined;
}) {
  const t = useT();
  const digits = usePrefs((s) => s.digits);
  const locale = usePrefs((s) => s.locale);
  const assist = useMemo(() => makeAssist(locale), [locale]);
  const panel = useUi((s) => s.panel);
  const setPanel = useUi((s) => s.setPanel);
  const push = useUi((s) => s.pushToast);
  // Same cache object for the life of the sheet; a grown sheet only swaps its dimensions in.
  const cache = useMemo(() => editor.caches.get(sheet.id, source), [editor, sheet.id, source]);
  const ed = useSyncExternalStore(editor.subscribe, editor.getSnapshot);
  // Looks (font, colours ...) behind the format ids that cells carry, fetched once per id.
  const styles = useMemo(
    () => new StyleStore((ids) => api.get<StyleInfo[]>(`/workbooks/${editor.workbookId}/styles`, { query: { ids: ids.join(",") } })),
    [editor],
  );
  useEffect(() => () => styles.dispose(), [styles]);
  useSyncExternalStore(styles.subscribe, styles.getVersion);
  const version = useSyncExternalStore(cache.subscribe, cache.getVersion);
  const [sel, setSel] = useState<Selection>(single({ r: 0, c: 0 }));
  const healthCount = useHealthCount(editor.workbookId, sheet);
  const finding = useUi((st) => st.find);
  const setFinding = useUi((st) => st.setFind);
  const [choice, setChoice] = useState<"freeze" | "structure" | null>(null);
  const hub = useUi((st) => st.hub);
  const setHub = useUi((st) => st.setHub);
  const [ctxMenu, setCtxMenu] = useState<{ x: number; y: number; label: string; entries: MenuEntry[] } | null>(null);
  const [typingReq, setTypingReq] = useState<{ id: string; n: number } | null>(null);
  const opCatalog = useOpLabels();
  const gridRef = useRef<GridHandle>(null);
  const jumpTo = useUi((st) => st.jump);
  useEffect(() => {
    if (!jumpTo || jumpTo.sheetId !== sheet.id) return;
    gridRef.current?.goTo(jumpTo.r, jumpTo.c);
    useUi.getState().setJump(null);
  }, [jumpTo, sheet.id]);
  const fileExtras = useFileExtras(editor.workbookId, hasReport);
  const sheetComments = useMemo(() => fileExtras.comments.filter((c) => c.sheet_id === sheet.id), [fileExtras, sheet.id]);
  // Ctrl+F (by physical key, so also on a Persian layout) opens Find instead of the browser's own
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.code === "KeyF" && !e.shiftKey) {
        e.preventDefault();
        setFinding(true);
      } else if ((e.ctrlKey || e.metaKey) && e.code === "KeyK" && !e.shiftKey) {
        e.preventDefault();
        setHub(true);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [setHub, setFinding]);
  // Shortcuts work wherever the focus is on the page (a toolbar button, the empty page), not only inside the grid.
  // The grid handles the same keys itself and marks the event as handled, so nothing runs twice; text boxes keep
  // their own undo.
  const keysRef = useRef<{ undo: () => void; redo: () => void; format: (k: "bold" | "italic" | "underline" | "strike") => void }>(
    { undo: () => undefined, redo: () => undefined, format: () => undefined },
  );
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.defaultPrevented || !(e.ctrlKey || e.metaKey) || e.altKey) return;
      if ((e.target as HTMLElement | null)?.closest?.("input,textarea,select,[contenteditable=true]")) return;
      const k = keysRef.current;
      if (e.code === "KeyZ") (e.shiftKey ? k.redo : k.undo)();
      else if (e.code === "KeyY") k.redo();
      else if (e.shiftKey) return;
      else if (e.code === "KeyB") k.format("bold");
      else if (e.code === "KeyI") k.format("italic");
      else if (e.code === "KeyU") k.format("underline");
      else if (e.code === "Digit5") k.format("strike");
      else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const active = sel.active;
  // A context menu is built before the right-click's own selection has been rendered, so its buttons read the
  // selection when they are pressed (a row inserted "above row 5" must not land above the row selected before).
  const selNow = useRef(sel);
  useEffect(() => { selNow.current = sel; });
  const rules = useValidations(editor.workbookId, sheet.id, version);
  const merges = useMerges(editor.workbookId, sheet.id, version);
  const rowHeights = useRowHeights(editor.workbookId, sheet.id, version);
  // Row heights: one undoable step; px from a border drag, points from the panel (null: the default again)
  const setHeights = (rows: number[], pt: number | null): Promise<void> =>
    editor.write(`/workbooks/${editor.workbookId}/sheets/${sheet.id}/row-heights`, (base_seq) => ({
      base_seq, sheet_id: sheet.id, rows, height: pt,
    }), "PUT").catch((e: unknown) => { fail(e); throw e; });
  const [mergeAsk, setMergeAsk] = useState(false);
  const mergeCells = (confirmClear: boolean) => {
    editor
      .write(`/workbooks/${editor.workbookId}/sheets/${sheet.id}/merge`, (base_seq) => ({
        base_seq, range: { sheet_id: sheet.id, r0: b.r0, c0: b.c0, r1: b.r1, c1: b.c1 }, confirm_clear: confirmClear,
      }))
      .then(() => setMergeAsk(false))
      .catch((e: unknown) => {
        if (e instanceof ApiError && e.details.some((d) => d.code === "merge.would_clear")) setMergeAsk(true);
        else {
          setMergeAsk(false);
          fail(e);
        }
      });
    gridRef.current?.focus();
  };
  const colourRules = useConditionalFormats(editor.workbookId, sheet.id, version);
  const [viewport, setViewport] = useState<{ r0: number; r1: number; c0: number; c1: number } | null>(null);
  const condLook = useConditionalLook(editor.workbookId, sheet.id, version, colourRules, viewport);
  const activeRule = listRuleAt(rules, active.r, active.c);
  /** Tick or untick a tick-box cell (the active one); false when the cell is not one. */
  const toggleCheck = (r: number, c: number): boolean => {
    const k = checkRuleAt(rules, r, c);
    if (!k || r !== active.r || c !== active.c) return false;
    const [on = "", off = ""] = k.items ?? [];
    commit(r, c, raw.trim() === on.trim() ? off : on);
    return true;
  };
  const { boxes: textBoxes, save: saveBoxes } = useTextBoxes(editor, sheet.id);
  const sparks = useSparklines(editor, sheet.id);
  const pivots = usePivots(editor.workbookId, sheet.id);
  const refreshPivot = async (p: Pivot) => {
    await editor.writeWrapped<RefreshAnswer & { result: null }>(refreshPath(editor.workbookId, sheet.id, p.id),
      (base_seq) => ({ base_seq, grand: t("pivot.grand"), blank: t("pivot.blank"),
        months: Array.from({ length: 12 }, (_, i) => t(`timeline.month.${i + 1}` as MessageKey)) }));
    await pivots.reload();
  };
  const pivotTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => {
    // a pivot that is set to follow its data refreshes shortly after an edit inside its source range
    editor.watchEdits((sid, edits) => {
      if (sid !== sheet.id) return;
      const hit = pivots.items.filter((p) => p.auto && p.out_r1 !== null && touches(p, edits));
      if (hit.length === 0) return;
      if (pivotTimer.current) clearTimeout(pivotTimer.current);
      pivotTimer.current = setTimeout(() => { hit.forEach((p) => void refreshPivot(p).catch(() => undefined)); }, 500);
    });
    return () => editor.watchEdits(null);
  });
  const shapeList = useShapes(editor, sheet.id);
  const [shapeSel, setShapeSel] = useState<string | null>(null);
  const [boxSel, setBoxSel] = useState<string | null>(null);
  const objects = useSheetObjects(editor.workbookId, sheet.id, version);
  const allCharts = useCharts(editor.workbookId);
  const [chartSel, setChartSel] = useState<string | null>(null);
  const [pivotOpen, setPivotOpen] = useState<ExcelPivot | null>(null);
  const [hiddenEx, setHiddenEx] = useState(() => hiddenIds(editor.workbookId));
  const placedHere = (allCharts.data ?? []).filter((c) => c.placement?.sheet_id === sheet.id);
  // an Excel chart that was turned into one of ours is not drawn twice
  const shownExcel = objects.charts.filter((c) => !hiddenEx.has(c.id) && !(allCharts.data ?? []).some((m) => m.origin === c.id));
  const priceLinks = usePriceLinks(editor.workbookId, sheet.id, version);
  const listOptions = useListOptions(editor.workbookId, sheet.id, activeRule, version);
  const address = `${columnLetters(active.c)}${active.r + 1}`;
  // With several cells selected the result goes right under them (like AutoSum), not over the data.
  const raw = (void version, cellRaw(cache.getCell(active.r, active.c).cell));
  const b = boundsOf(sel);
  const multi = b.r0 !== b.r1 || b.c0 !== b.c1;
  const fnTarget = b.r0 === b.r1 && b.c0 === b.c1 ? active : { r: b.r1 + 1, c: b.c0 };
  const sum = (void version, summarize(cache, b));

  const qc = useQueryClient();
  const fr = sheet.frozen?.rows ?? 0;
  const fcols = sheet.frozen?.cols ?? 0;
  const freezeValue = fr === 0 && fcols === 0 ? "none" : fr === 1 && fcols === 0 ? "row"
    : fr === 0 && fcols === 1 ? "col" : fr === 1 && fcols === 1 ? "both" : "custom";
  const freeze = (how: string) => {
    const [rows, cols] = how === "row" ? [1, 0] : how === "col" ? [0, 1] : how === "both" ? [1, 1]
      : how === "here" ? [selNow.current.active.r, selNow.current.active.c] : how === "custom" ? [fr, fcols] : [0, 0];
    api.put(`/workbooks/${editor.workbookId}/sheets/${sheet.id}/frozen`, { rows: Math.min(rows, 100), cols: Math.min(cols, 26) })
      .then(() => qc.invalidateQueries({ queryKey: ["workbook", editor.workbookId] }))
      .catch(fail);
  };
  const restructure = (how: string) => {
    const cur = boundsOf(selNow.current);
    const nr = cur.r1 - cur.r0 + 1;
    const nc = cur.c1 - cur.c0 + 1;
    const [axis, op, at, count] = how === "insertRowAbove" ? ["row", "insert", cur.r0, nr]
      : how === "insertRowBelow" ? ["row", "insert", cur.r1 + 1, nr]
      : how === "deleteRows" ? ["row", "delete", cur.r0, nr]
      : how === "insertColLeft" ? ["col", "insert", cur.c0, nc]
      : how === "insertColRight" ? ["col", "insert", cur.c1 + 1, nc]
      : ["col", "delete", cur.c0, nc];
    editor
      .write(`/workbooks/${editor.workbookId}/sheets/${sheet.id}/structure`, (base_seq) => ({ base_seq, axis, op, at, count }))
      .catch(fail);
  };
  const fail = (e: unknown) => {
    if (e instanceof ApiError && e.code === "version_conflict") return; // the banner says it, in more words
    push("error", e instanceof RangeError ? t("edit.rangeTooLarge") : t(errorKey(e)));
  };
  const paste = (edits: CellEdit[]) => {
    editor.edit(sheet.id, edits).catch(fail);
  };
  // Cells copied here: pasting them back asks what should come along (values, look, or both).
  const [asking, setAsking] = useState<string | null>(null);
  const onCopied = (bounds: RangeBounds, text: string) => rememberCopy(editor.workbookId, { sheetId: sheet.id, bounds, text });
  const runPaste = (mode: PasteMode, text: string) => {
    const src = lastCopy(editor.workbookId);
    const sel = boundsOf(selNow.current);
    const look = () => {
      if (!src) return;
      const rg = (x: RangeBounds, sheetId: string) => ({ sheet_id: sheetId, r0: x.r0, c0: x.c0, r1: x.r1, c1: x.c1 });
      editor
        .write(`/workbooks/${editor.workbookId}/sheets/${sheet.id}/paste-format`, (base_seq) => ({
          base_seq, source: rg(src.bounds, src.sheetId), target: rg(sel, sheet.id),
        }))
        .catch(fail);
    };
    if (mode !== "formats") gridRef.current?.paste(text, true);
    if (mode !== "values") look();
  };
  const onPasteText = (text: string): boolean => {
    if (!isOwnCopy(lastCopy(editor.workbookId), text)) return false;
    const m = readMode();
    if (m) runPaste(m, text);
    else setAsking(text);
    return true;
  };
  const pasteSpecial = () => {
    navigator.clipboard.readText().then((text) => {
      if (isOwnCopy(lastCopy(editor.workbookId), text)) setAsking(text);
      else push("info", t("paste.noCopy"));
    }).catch(() => push("info", t("ctx.pasteFailed")));
  };
  const fill = (plan: FillPlan) => {
    const range = (x: typeof b) => ({ sheet_id: sheet.id, r0: x.r0, c0: x.c0, r1: x.r1, c1: x.c1 });
    editor
      .write(`/workbooks/${editor.workbookId}/sheets/${sheet.id}/fill`, (base_seq) => ({
        base_seq, source: range(plan.source), target: range(plan.target),
      }))
      .catch(fail);
  };
  // Text such as 1405/08/23 only changes with the calendar once it is a real date: giving cells a date format
  // also turns the date-like text in them (that the grid has loaded) into dates, as typing it would have.
  const convertTextDates = () => {
    if ((b.r1 - b.r0 + 1) * (b.c1 - b.c0 + 1) > 20_000) return;
    const edits: CellEdit[] = [];
    for (let r = b.r0; r <= b.r1; r++) {
      for (let c = b.c0; c <= b.c1; c++) {
        const v = cache.getCell(r, c).cell?.v;
        const iso = v?.k === "str" ? parseDateText(v.s, calendar) : null;
        if (iso !== null) edits.push({ r, c, value: { k: "date", iso } });
      }
    }
    if (edits.length === 0) return;
    return editor.edit(sheet.id, edits).then(() => push("info", t("format.datesConverted", { n: formatNumber(edits.length, digits, 0) })));
  };
  const format = (change: FormatChange) => {
    // every range kept with Ctrl gets the change, one after the other
    allBounds(sel)
      .reduce<Promise<unknown>>((done, rb) => done.then(() => editor
        .write(`/workbooks/${editor.workbookId}/sheets/${sheet.id}/format`, (base_seq) => ({
          base_seq, range: { sheet_id: sheet.id, r0: rb.r0, c0: rb.c0, r1: rb.r1, c1: rb.c1 }, change,
        }))), Promise.resolve())
      .then(() => (isDateCode(change.number_format) ? convertTextDates() : undefined))
      .catch(fail);
    gridRef.current?.focus(); // so the next shortcut and arrow key go to the grid
  };
  const activeCell = (void version, cache.getCell(active.r, active.c).cell);
  styles.need(activeCell?.s);
  const look = styles.get(activeCell?.s);
  const formatKey = (k: "bold" | "italic" | "underline" | "strike") => format({ [k]: !look?.[k] });
  const clipboardProblem = (reason: "notLoaded" | "tooLarge") =>
    push("error", t(reason === "notLoaded" ? "clipboard.notLoaded" : "clipboard.tooLarge"));
  const calendar = usePrefs((s) => s.calendar);

  // Header filter: a view kept by the server (rows it hides, the criteria); not an edit, so not in undo.
  const filterKey = ["filter", editor.workbookId, sheet.id];
  const filterQ = useQuery({
    queryKey: filterKey,
    queryFn: () => api.get<FilterState>(`/workbooks/${editor.workbookId}/sheets/${sheet.id}/filter`),
    retry: false,
    staleTime: Infinity,
  });
  const fstate = filterQ.data;
  const hiddenRows = useMemo(() => fstate?.hidden ?? [], [fstate]);
  const isHiddenRow = (r: number) => hiddenRows.some(([a, z]) => r >= a && r <= z);
  const filterSpec = fstate?.filter ?? null;
  const [menu, setMenu] = useState<{ c: number; anchor: DOMRect } | null>(null);
  const [pick, setPick] = useState<DOMRect | null>(null);
  const [askPrice, setAskPrice] = useState<Pending | null>(null);
  const putFilter = (spec: FilterSpec | null) =>
    api.put<FilterState>(`/workbooks/${editor.workbookId}/sheets/${sheet.id}/filter`, { filter: spec })
      .then((out) => {
        qc.setQueryData(filterKey, out);
        editor.caches.refreshAll(); // SUBTOTAL and friends depend on which rows are shown
        setMenu(null);
      })
      .catch(fail);
  const toggleFilter = async () => {
    if (filterQ.isError) {
      push("error", t("filter.unsupported"));
      return;
    }
    if (filterSpec) {
      void putFilter(null);
      return;
    }
    try {
      const rg = await api.get<{ r0: number; c0: number; r1: number; c1: number }>(
        `/workbooks/${editor.workbookId}/sheets/${sheet.id}/current-region`, { query: { r: String(active.r), c: String(active.c) } });
      await putFilter({ range: rg, columns: {} });
    } catch (e) {
      fail(e);
    }
  };
  const applyColumn = (c: number, crit: Criterion | null) => {
    if (!filterSpec) return;
    const columns = { ...filterSpec.columns };
    if (crit) columns[String(c)] = crit;
    else delete columns[String(c)];
    void putFilter({ range: filterSpec.range, columns });
  };
  const slicerKey = `${editor.workbookId}/${sheet.id}`;
  const [slicerState, setSlicerState] = useState<{ key: string; cols: number[] }>({ key: slicerKey, cols: readSlicers(editor.workbookId, sheet.id) });
  const slicerCols = slicerState.key === slicerKey ? slicerState.cols : readSlicers(editor.workbookId, sheet.id);
  const saveSlicers = (next: number[]) => {
    setSlicerState({ key: slicerKey, cols: next });
    writeSlicers(editor.workbookId, sheet.id, next);
  };
  const [timelineState, setTimelineState] = useState<{ key: string; cols: number[] }>({ key: slicerKey, cols: readSlicers(editor.workbookId, sheet.id, "timelines") });
  const timelineCols = timelineState.key === slicerKey ? timelineState.cols : readSlicers(editor.workbookId, sheet.id, "timelines");
  const saveTimelines = (next: number[]) => {
    setTimelineState({ key: slicerKey, cols: next });
    writeSlicers(editor.workbookId, sheet.id, next, "timelines");
  };
  const filterRef = useRef<() => void>(() => undefined);
  useEffect(() => {
    filterRef.current = () => void toggleFilter();
  });
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.shiftKey && e.code === "KeyL") {
        e.preventDefault();
        filterRef.current();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const [hintClosed, setHintClosed] = useState(false);
  const commit = (r: number, c: number, text: string) => {
    setHintClosed(true);
    const rule = listRuleAt(rules, r, c);
    if (rule && rule.show_error !== false && r === active.r && c === active.c && !allowed(rule, listOptions, text)) {
      push("error", refusal(rule, t("validation.default")));
      return;
    }
    const linked = priceLinks.get(`${r}:${c}`);
    if (isUrl(text) && text.trim() !== linked?.url) {
      setAskPrice({ r, c, url: text.trim() }); // a web address: offer to read its price instead of storing the text
      return;
    }
    if (linked) void removePriceLink(editor.workbookId, sheet.id, r, c).then(() => qc.invalidateQueries({ queryKey: ["price-links"] })); // typed over: no longer a price link
    const asText = styles.get(cache.getCell(r, c).cell?.s)?.number_format === "@"; // a Text cell keeps what is typed
    editor.edit(sheet.id, [editFor(r, c, text, { calendar, asText })]).catch(fail);
  };
  const commitMany = (cells: { r: number; c: number }[], text: string) => {
    setHintClosed(true);
    const refused = cells.map(({ r, c }) => listRuleAt(rules, r, c)).find((v) => v && v.show_error !== false && v.items && text !== "" && !v.items.includes(text));
    if (refused) {
      push("error", refusal(refused, t("validation.default")));
      return;
    }
    for (const { r, c } of cells) {
      if (priceLinks.get(`${r}:${c}`)) void removePriceLink(editor.workbookId, sheet.id, r, c).then(() => qc.invalidateQueries({ queryKey: ["price-links"] }));
    }
    editor.edit(sheet.id, cells.map(({ r, c }) => editFor(r, c, text, { calendar, asText: styles.get(cache.getCell(r, c).cell?.s)?.number_format === "@" }))).catch(fail);
  };
  const autoFunction = (fn: AutoFunction) => {
    const edits = autoFormulas(b, fn, (r, c) => cellRaw(cache.getCell(r, c).cell), sheet.row_count);
    if (edits.length === 0) return push("info", t("auto.nothing"));
    // the result goes under the numbers: never on top of something that is already there
    const taken = occupiedTarget(edits, b, (r, c) => cellRaw(cache.getCell(r, c).cell));
    if (taken) return push("info", t("auto.occupied", { cell: rangeRef({ r0: taken.r, c0: taken.c, r1: taken.r, c1: taken.c }) }));
    editor.edit(sheet.id, edits.map((e) => editFor(e.r, e.c, e.text, { calendar }))).catch(fail);
  };
  const clear = (rb: typeof b | (typeof b)[]) => {
    editor.clear(sheet.id, rb, hiddenRows.length ? (r) => isHiddenRow(r) : undefined).catch(fail);
  };
  const undo = () => {
    editor.undo().catch(fail); // does nothing when there is nothing to undo
  };
  const redo = () => {
    if (ed.canRedo) editor.redo().catch(fail);
  };
  useEffect(() => {
    keysRef.current = { undo, redo, format: formatKey };
  });

  const panelTask = (k: "history" | "share" | "borders" | "explain" | "health" | "validation" | "condformat" | "tables" | "charts" | "tools" | "export" | "print" | "prices" | "report" | "functions" | "fileextras" | "goalseek" | "sparkline" | "shapes" | "tablestyle" | "slicer" | "timeline" | "pivotreport", label: string): AreaTask => ({
    label, pressed: panel === k, onClick: () => setPanel(panel === k ? null : k),
  });
  const tasks: Partial<Record<TaskKey, AreaTask>> = {
    operations: { label: t("area.operations"), pressed: panel === "operations", onClick: () => setPanel(panel === "operations" ? null : "operations") },
    functions: panelTask("functions", t("shell.functions")),
    tables: panelTask("tables", t("shell.tables")),
    filter: { label: t("filter.toggle"), pressed: Boolean(filterSpec), disabled: filterQ.isError,
      title: filterQ.isError ? t("filter.unsupported") : undefined, onClick: () => void toggleFilter() },
    find: { label: t("shell.find"), pressed: finding, onClick: () => setFinding(!finding) },
    textbox: { label: t("shell.textbox"), onClick: () => {
      const box = newBox(active.r, active.c);
      saveBoxes([...textBoxes, box]);
      setBoxSel(box.id);
      push("info", t("textbox.added"));
    } },
    freeze: { label: t("freeze.label"), pressed: freezeValue !== "none", onClick: () => setChoice("freeze") },
    structure: { label: t("structure.label"), onClick: () => setChoice("structure") },
    charts: panelTask("charts", t("shell.charts")),
    pivot: { label: t("shell.pivot"), onClick: () => {
      useUi.getState().setOpSeed({ type: "pivot", params: {} });
      setPanel("operations");
    } },
    group: { label: t("area.group"), onClick: () => {
      useUi.getState().setOpSeed({ type: "group_aggregate", params: {} });
      setPanel("operations");
    } },
    history: panelTask("history", t("shell.history")),
    explain: panelTask("explain", t("shell.explain")),
    health: panelTask("health", t("shell.health")),
    validation: panelTask("validation", t("shell.validation")),
    condformat: panelTask("condformat", t("shell.condformat")),
    borders: panelTask("borders", t("shell.borders")),
    share: panelTask("share", t("shell.share")),
    export: panelTask("export", t("shell.export")),
    print: panelTask("print", t("shell.print")),
    goalseek: panelTask("goalseek", t("shell.goalseek")),
    sparkline: panelTask("sparkline", t("shell.sparkline")),
    pivotreport: panelTask("pivotreport", t("shell.pivotReport")),
    shapes: panelTask("shapes", t("shell.shapes")),
    tablestyle: panelTask("tablestyle", t("shell.tablestyle")),
    timeline: { label: t("shell.timeline"), pressed: panel === "timeline", disabled: filterQ.isError, title: filterQ.isError ? t("filter.unsupported") : undefined,
      onClick: () => { if (panel === "timeline") { setPanel(null); return; } void (filterSpec ? Promise.resolve() : toggleFilter()).then(() => setPanel("timeline")); } },
    slicer: { label: t("shell.slicer"), pressed: panel === "slicer", disabled: filterQ.isError, title: filterQ.isError ? t("filter.unsupported") : undefined,
      onClick: () => { if (panel === "slicer") { setPanel(null); return; } void (filterSpec ? Promise.resolve() : toggleFilter()).then(() => setPanel("slicer")); } },
    prices: panelTask("prices", t("shell.prices")),
    tools: panelTask("tools", t("shell.tools")),
    ...(hasReport ? { report: panelTask("report", t("shell.report")), fileextras: panelTask("fileextras", t("shell.fileextras")) } : {}),
  };

  const openOp = (type: string) => {
    useUi.getState().setOpSeed({ type, params: {} });
    setPanel("operations");
  };
  const onGridContext = (g: GridContext) => {
    const input = {
      t, tasks, ops: opCatalog, activeIsError: activeCell?.v?.k === "err",
      actions: {
        copy: () => { void gridRef.current?.copy().then((ok) => { if (!ok) push("info", t("ctx.copyFailed")); }); },
        cut: () => { void gridRef.current?.cut().then((ok) => { if (!ok) push("info", t("ctx.copyFailed")); }); },
        paste: () => {
          navigator.clipboard.readText().then((text) => gridRef.current?.paste(text)).catch(() => push("info", t("ctx.pasteFailed")));
        },
        pasteSpecial,
        clear: () => clear(boundsOf(selNow.current)),
        restructure,
        freezeHere: () => freeze("here"),
        runOp: openOp,
        openHub: () => setHub(true),
      },
    };
    const [label, entries] = g.kind === "col" ? [t("ctx.column"), columnMenu(input)]
      : g.kind === "row" ? [t("ctx.row"), rowMenu(input)]
      : g.kind === "corner" ? [t("ctx.corner"), sheetMenu(input)]
      : [t("ctx.cell"), cellMenu(input)];
    setCtxMenu({ x: g.x, y: g.y, label, entries });
  };
  const refreshCharts = () => { void qc.invalidateQueries({ queryKey: ["charts", editor.workbookId] }); void qc.invalidateQueries({ queryKey: ["chart-data"] }); };
  const moveChart = (spec: ChartSpec, placement: ChartPlacement | null) => {
    if (!spec.id) return;
    const next = { ...spec, placement };
    qc.setQueryData<ChartSpec[]>(["charts", editor.workbookId], (old) => old?.map((c) => (c.id === spec.id ? next : c)));
    updateChart(spec.id, next).then(refreshCharts, () => { push("error", t("sheetobj.moveFailed")); refreshCharts(); });
  };
  const onChartContext = (kind: "excel" | "mine", id: string, x: number, y: number, size: { w: number; h: number }) => {
    if (kind === "excel") {
      const ex = objects.charts.find((c) => c.id === id);
      if (!ex) return;
      const a = ex.anchor;
      const place: ChartPlacement = { sheet_id: sheet.id, r: a.r0, c: a.c0, dx: a.dx0, dy: a.dy0, w: Math.min(2000, Math.max(120, Math.round(size.w))), h: Math.min(2000, Math.max(80, Math.round(size.h))) };
      const made = convertedSpec(ex, editor.workbookId, place);
      setCtxMenu({ x, y, label: t("ctx.chartExcel"), entries: excelChartMenu(t, {
        convert: made ? () => {
          createChart(editor.workbookId, made).then(() => { setHiddenEx(hideId(editor.workbookId, id)); refreshCharts(); push("info", t("sheetobj.converted")); },
            () => push("error", t("sheetobj.convertFailed")));
        } : null,
        hide: () => setHiddenEx(hideId(editor.workbookId, id)),
      }) });
      return;
    }
    const mine = placedHere.find((c) => c.id === id);
    if (!mine) return;
    setCtxMenu({ x, y, label: t("ctx.chartMine"), entries: myChartMenu(t, {
      edit: () => navigate(`/workbooks/${editor.workbookId}/charts/${id}`),
      fullscreen: () => navigate(`/workbooks/${editor.workbookId}/charts/${id}`),
      remove: () => { moveChart(mine, null); setChartSel(null); },
    }) });
  };
  const buildPivot = (p: ExcelPivot) => {
    const plan = rebuild(p, sheet.name);
    if (!plan.ok) return;
    useUi.getState().setOpSeed(plan.seed);
    setPivotOpen(null);
    setPanel("operations");
  };
  const onBoxContext = (id: string, x: number, y: number) => {
    const box = textBoxes.find((bx) => bx.id === id);
    if (!box) return;
    const save = (next: typeof box) => saveBoxes(textBoxes.map((bx) => (bx.id === id ? fit(next) : bx)));
    setCtxMenu({ x, y, label: t("ctx.textbox"), entries: textBoxMenu(t, {
      edit: () => setTypingReq({ id, n: Date.now() }),
      larger: () => save({ ...box, size: box.size + 2 }),
      smaller: () => save({ ...box, size: box.size - 2 }),
      bold: () => save({ ...box, bold: !box.bold }),
      remove: () => { saveBoxes(textBoxes.filter((bx) => bx.id !== id)); setBoxSel(null); },
    }) });
  };

  return (
    <>
      <header className="wbs-top">
        <h1 className="wbs-name"><bdi>{name}</bdi></h1>
        <span className="wbs-save muted" role="status">
          {ed.pending > 0 ? t("shell.saveSaving") : ed.failed ? t("shell.saveError") : ed.canUndo ? t("shell.saveSaved") : ""}
        </span>
        <Button variant="ghost" icon disabled={!ed.canUndo} onClick={undo} title={ed.canUndo ? t("shell.undo") : t("shell.undoDisabled")}
          aria-label={t("shell.undo")}><Icon name="undo" className="icon-mirror" /></Button>
        <Button variant="ghost" icon disabled={!ed.canRedo} onClick={redo} title={ed.canRedo ? t("shell.redo") : t("shell.redoDisabled")}
          aria-label={t("shell.redo")}><Icon name="redo" className="icon-mirror" /></Button>
        {activeCell?.v?.k === "err" ? (
          <Button size="sm" onClick={() => setPanel("explain")}>{t("explain.why")}</Button>
        ) : null}
        {healthCount > 0 ? (
          <Button size="sm" onClick={() => setPanel(panel === "health" ? null : "health")} aria-pressed={panel === "health"}>
            {t("health.badge", { count: healthCount })}
          </Button>
        ) : null}
        <span className="spacer" />
        <Button variant="primary" onClick={() => setHub(true)} aria-haspopup="dialog" title={t("hub.search")}>
          <Icon name="tools" />
          {t("hub.title")}
        </Button>
      </header>
      {choice ? (
        <PanelModal label={choice === "freeze" ? t("freeze.label") : t("structure.label")} onClose={() => setChoice(null)}>
          <h2>{choice === "freeze" ? t("freeze.label") : t("structure.label")}</h2>
          <div className="choice-list">
            {(choice === "freeze"
              ? (["none", "row", "col", "both", "here"] as const).map((k) => ({ k, text: t(`freeze.${k}`), on: freezeValue === k }))
              : (["insertRowAbove", "insertRowBelow", "deleteRows", "insertColLeft", "insertColRight", "deleteCols"] as const)
                .map((k) => ({ k, text: t(`structure.${k}`), on: false }))
            ).map((o) => (
              <Button key={o.k} aria-pressed={choice === "freeze" ? o.on : undefined} onClick={() => {
                if (choice === "freeze") freeze(o.k);
                else restructure(o.k);
                setChoice(null);
              }}>{o.text}</Button>
            ))}
          </div>
        </PanelModal>
      ) : null}
      {panel === "operations" ? (
        <PanelModal label={t("opPanel.title")} onClose={() => setPanel(null)}>
          <OperationPanel workbookId={editor.workbookId} sheet={sheet} bounds={b} cache={cache} editor={editor}
            onClose={() => setPanel(null)} />
        </PanelModal>
      ) : null}
      {panel === "borders" ? (
        <PanelModal label={t("borders.title")} onClose={() => setPanel(null)}>
          <BordersPanel onClose={() => setPanel(null)} onApply={(borders) => {
            format({ borders });
            return Promise.resolve();
          }} />
        </PanelModal>
      ) : null}
      {panel === "share" ? (
        <PanelModal label={t("share.title")} onClose={() => setPanel(null)}>
          <SharePanel workbookId={editor.workbookId} onClose={() => setPanel(null)} />
        </PanelModal>
      ) : null}
      {panel === "functions" ? (
        <PanelModal label={t("fnlib.title")} onClose={() => { setPanel(null); useUi.getState().setFunctionPick(null); }}>
          <FunctionLibrary initialId={useUi.getState().functionPick ?? undefined}
            selectionRef={rangeRef(b)} selectionIsRange={b.r0 !== b.r1 || b.c0 !== b.c1}
            target={{ ref: `${columnLetters(fnTarget.c)}${fnTarget.r + 1}`, hasContent: fnTarget.r === active.r && fnTarget.c === active.c ? raw !== "" : cellRaw(cache.getCell(fnTarget.r, fnTarget.c).cell) !== "" }}
            wholeTable={(ref) => wholeTableRef(ref, (r, c) => cache.getCell(r, c).cell, sheet.col_count)}
            onClose={() => { setPanel(null); useUi.getState().setFunctionPick(null); }}
            onInsert={(formula) => editor.edit(sheet.id, [editFor(fnTarget.r, fnTarget.c, formula, { calendar })]).catch((e: unknown) => { fail(e); throw e; })} />
        </PanelModal>
      ) : null}
      {panel === "condformat" ? (
        <PanelModal label={t("condformat.title")} onClose={() => setPanel(null)}>
          <CondFormatPanel sheet={sheet} bounds={b} rules={colourRules} onClose={() => setPanel(null)}
            onApply={(range, rule) => editor.write(`/workbooks/${editor.workbookId}/sheets/${sheet.id}/conditional-formats`,
              (base_seq) => ({ base_seq, range: { sheet_id: sheet.id, ...range }, rule }), "PUT")
              .catch((e: unknown) => { fail(e); throw e; })} />
        </PanelModal>
      ) : null}
      {panel === "validation" ? (
        <PanelModal label={t("validation.title")} onClose={() => setPanel(null)}>
          <ValidationPanel sheet={sheet} bounds={b} rules={rules} onClose={() => setPanel(null)}
            onApply={(range, rule) => editor.write(`/workbooks/${editor.workbookId}/sheets/${sheet.id}/validations`,
              (base_seq) => ({ base_seq, range: { sheet_id: sheet.id, ...range }, validation: rule }), "PUT")
              .catch((e: unknown) => { fail(e); throw e; })} />
        </PanelModal>
      ) : null}
      {panel === "explain" ? (
        <PanelModal label={t("explain.title", { cell: "" })} onClose={() => setPanel(null)}>
          <ExplainPanel workbookId={editor.workbookId} sheetId={sheet.id} r={sel.active.r} c={sel.active.c} version={version}
            onGo={(r, c) => { setPanel(null); gridRef.current?.goTo(r, c); }} onClose={() => setPanel(null)} />
        </PanelModal>
      ) : null}
      {panel === "health" ? (
        <PanelModal label={t("health.title")} onClose={() => setPanel(null)}>
          <SuggestionsPanel workbookId={editor.workbookId} sheet={sheet} bounds={b} onClose={() => setPanel(null)}
            onGo={(r, c) => { setPanel(null); gridRef.current?.goTo(r, c); }}
            onUnmerge={() => editor.write(`/workbooks/${editor.workbookId}/sheets/${sheet.id}/unmerge`, (base_seq) => ({ base_seq, fill: true })).catch(fail)} />
        </PanelModal>
      ) : null}
      {panel === "prices" ? (
        <PanelModal label={t("price.title")} onClose={() => setPanel(null)}>
          <PricePanel editor={editor} sheet={sheet} links={priceLinks} onClose={() => setPanel(null)} />
        </PanelModal>
      ) : null}
      {askPrice ? (
        <PriceDialog pending={askPrice} editor={editor} sheet={sheet} onDone={() => setAskPrice(null)}
          onKeepText={(p) => editor.edit(sheet.id, [editFor(p.r, p.c, p.url, { calendar, asText: true })]).catch(fail)} />
      ) : null}
      {panel === "timeline" && filterSpec ? (
        <PanelModal label={t("timeline.title")} onClose={() => setPanel(null)}>
          <SlicerPanel timeline c0={filterSpec.range.c0} c1={filterSpec.range.c1} taken={timelineCols}
            nameOf={(c) => { const v = cache.getCell(filterSpec.range.r0, c).cell?.v; return v ? (v.k === "str" ? v.s : v.k === "num" ? String(v.n) : "") : ""; }}
            onPick={(c) => { saveTimelines([...timelineCols, c]); setPanel(null); }} onClose={() => setPanel(null)} />
        </PanelModal>
      ) : null}
      {panel === "slicer" && filterSpec ? (
        <PanelModal label={t("slicer.title")} onClose={() => setPanel(null)}>
          <SlicerPanel c0={filterSpec.range.c0} c1={filterSpec.range.c1} taken={slicerCols}
            nameOf={(c) => { const v = cache.getCell(filterSpec.range.r0, c).cell?.v; return v ? (v.k === "str" ? v.s : v.k === "num" ? String(v.n) : "") : ""; }}
            onPick={(c) => { saveSlicers([...slicerCols, c]); setPanel(null); }} onClose={() => setPanel(null)} />
        </PanelModal>
      ) : null}
      {panel === "tablestyle" ? (
        <PanelModal label={t("tstyle.title")} onClose={() => setPanel(null)}>
          <TableStylePanel editor={editor} sheetId={sheet.id} bounds={b} cellAt={(r, c) => cache.getCell(r, c).cell} onClose={() => setPanel(null)} />
        </PanelModal>
      ) : null}
      {panel === "shapes" ? (
        <PanelModal label={t("shapes.title")} onClose={() => setPanel(null)}>
          <ShapesPanel at={{ r: active.r, c: active.c }} shapes={shapeList.shapes} save={shapeList.save}
            onAdded={(id) => { setShapeSel(id); setBoxSel(null); setChartSel(null); }} onClose={() => setPanel(null)} />
        </PanelModal>
      ) : null}
      {panel === "pivotreport" ? (
        <PanelModal label={t("pivot.title")} onClose={() => setPanel(null)}>
          <PivotPanel bounds={b} items={pivots.items}
            fieldsOf={async (r) => (await loadFields(editor.workbookId, sheet.id, r, t("pivot.blank"))).fields}
            build={async (p: Pivot) => { await pivots.save([...pivots.items.filter((x) => x.id !== p.id), p]); await refreshPivot(p); }}
            remove={(id) => pivots.save(pivots.items.filter((x) => x.id !== id))} onClose={() => setPanel(null)} />
        </PanelModal>
      ) : null}
      {panel === "sparkline" ? (
        <PanelModal label={t("spark.title")} onClose={() => setPanel(null)}>
          <SparklinePanel bounds={b} rtl={sheet.rtl} items={sparks.items} save={sparks.save} onClose={() => setPanel(null)} />
        </PanelModal>
      ) : null}
      {panel === "goalseek" ? (
        <PanelModal label={t("goal.title")} onClose={() => setPanel(null)}>
          <GoalSeekPanel workbookId={editor.workbookId} sheet={sheet} selected={{ r: active.r, c: active.c }}
            onApply={(r, c, text) => editor.edit(sheet.id, [editFor(r, c, text)])} onClose={() => setPanel(null)} />
        </PanelModal>
      ) : null}
      {panel === "print" ? (
        <PanelModal label={t("print.title")} onClose={() => setPanel(null)}>
          <PrintPanel workbookId={editor.workbookId} sheet={sheet} bounds={b} hiddenRows={hiddenRows} rowHeights={rowHeights} merges={merges}
            shapes={shapeList.shapes} boxes={textBoxes} onClose={() => setPanel(null)} />
        </PanelModal>
      ) : null}
      {panel === "export" ? (
        <PanelModal label={t("export.title")} onClose={() => setPanel(null)}>
          <ExportPanel workbookId={editor.workbookId} sheet={sheet} onClose={() => setPanel(null)} />
        </PanelModal>
      ) : null}
      {pivotOpen ? (
        <PanelModal label={t("sheetobj.pivotTitle", { name: pivotOpen.name })} onClose={() => setPivotOpen(null)}>
          <PivotInfo pivot={pivotOpen} sheetName={sheet.name} onBuild={buildPivot} onClose={() => setPivotOpen(null)} />
        </PanelModal>
      ) : null}
      {panel === "charts" ? (
        <PanelModal label={t("charts.title")} onClose={() => setPanel(null)} wide>
          <ChartsPanel workbookId={editor.workbookId} sheet={sheet} bounds={b} cache={cache} onClose={() => setPanel(null)} />
        </PanelModal>
      ) : null}
      {panel === "tables" ? (
        <PanelModal label={t("tables.title")} onClose={() => setPanel(null)} wide>
          <TablesPanel workspaceId={workspaceId} workbookId={editor.workbookId} sheet={sheet} bounds={b} active={active}
            editor={editor} onClose={() => setPanel(null)} />
        </PanelModal>
      ) : null}
      {panel === "tools" ? (
        <ToolsPanel workbookId={editor.workbookId} sheet={sheet} bounds={b} editor={editor} cache={cache} onClose={() => setPanel(null)} />
      ) : null}
      {ed.conflict ? (
        <div className="wbs-conflict" role="alert">
          <div>
            <strong>{t("conflict.title")}</strong>
            <div>{t("conflict.body")}</div>
          </div>
          <Button onClick={() => editor.dismissConflict()}>{t("common.dismiss")}</Button>
        </div>
      ) : null}
      <FormatBar look={look} onChange={format} onAuto={autoFunction} onMerge={() => mergeCells(false)} />
      {hub ? <WorkHub tasks={tasks} onClose={() => setHub(false)} onOperation={openOp}
        onFunction={(id) => { useUi.getState().setFunctionPick(id); setPanel("functions"); }} /> : null}
      {ctxMenu ? <ContextMenu x={ctxMenu.x} y={ctxMenu.y} label={ctxMenu.label} entries={ctxMenu.entries} onClose={() => setCtxMenu(null)} /> : null}
      {mergeAsk ? (
        <div className="wbs-conflict" role="alertdialog" aria-label={t("merge.confirmTitle")}>
          <div>
            <strong>{t("merge.confirmTitle")}</strong>
            <div>{t("merge.confirmBody")}</div>
          </div>
          <Button onClick={() => mergeCells(true)}>{t("merge.confirmYes")}</Button>
          <Button onClick={() => setMergeAsk(false)}>{t("common.cancel")}</Button>
        </div>
      ) : null}
      {finding ? (
        <FindBar workbookId={editor.workbookId} sheetId={sheet.id} active={sel.active}
          onGo={(r, c) => gridRef.current?.goTo(r, c)}
          onClose={() => { setFinding(false); document.querySelector<HTMLElement>("[role=grid]")?.focus(); }} />
      ) : null}
      <div className="wbs-formula" role="group" aria-label={t("shell.formulaBar")}>
        <span className="wbs-addr" dir="ltr" aria-label={t("shell.cellAddress")}>{address}</span>
        <ValueBar key={`${active.r}:${active.c}`} raw={raw} label={t("shell.formulaBar")}
          onCommit={(text) => commit(active.r, active.c, text)} />
        {activeRule && activeRule.show_dropdown !== false && listOptions && listOptions.length > 0 ? (
          <select className="wbs-picker" aria-label={t("validation.pick")} value=""
            onChange={(e) => { if (e.target.value !== "") commit(active.r, active.c, e.target.value); }}>
            <option value="">{t("validation.pick")}</option>
            {listOptions.map((o) => <option key={o} value={o}>{o}</option>)}
          </select>
        ) : null}
      </div>
      <div className="wbs-grid gv-host">
        {sheet.row_count === 0 && !hintClosed ? (
          <EmptySheetHint onType={() => { setHintClosed(true); gridRef.current?.goTo(0, 0); gridRef.current?.focus(); }}
            onTools={() => setHub(true)} onImport={() => navigate("/home")} onClose={() => setHintClosed(true)} />
        ) : null}
        {filterSpec ? (
          <TimelineBar workbookId={editor.workbookId} sheetId={sheet.id} version={JSON.stringify(filterSpec.columns)}
            cols={timelineCols.filter((c) => c >= filterSpec.range.c0 && c <= filterSpec.range.c1)}
            titleOf={(c) => { const v = cache.getCell(filterSpec.range.r0, c).cell?.v; return v ? (v.k === "str" ? v.s : v.k === "num" ? String(v.n) : "") : ""; }}
            onApply={(c, crit) => applyColumn(c, crit)} onRemove={(c) => saveTimelines(timelineCols.filter((x) => x !== c))} />
        ) : null}
        {filterSpec ? (
          <SlicerBar workbookId={editor.workbookId} sheetId={sheet.id} version={JSON.stringify(filterSpec.columns)}
            cols={slicerCols.filter((c) => c >= filterSpec.range.c0 && c <= filterSpec.range.c1)}
            titleOf={(c) => { const v = cache.getCell(filterSpec.range.r0, c).cell?.v; return v ? (v.k === "str" ? v.s : v.k === "num" ? String(v.n) : "") : ""; }}
            onApply={(c, crit) => applyColumn(c, crit)} onRemove={(c) => saveSlicers(slicerCols.filter((x) => x !== c))} />
        ) : null}
        {asking !== null ? (
          <PasteChoice onClose={() => setAsking(null)} onPick={(m) => { const x = asking; setAsking(null); runPaste(m, x); }} />
        ) : null}
        <Grid assist={assist} onContextRequest={onGridContext} source={source} cache={cache} rtl={sheet.rtl} onSelectionChange={setSel} handleRef={gridRef} onFill={fill} frozen={sheet.frozen} styles={styles} onFormatKey={formatKey} condLook={condLook} onViewport={setViewport} rowHeights={rowHeights}
          onRowHeight={(rows, px) => { setHeights(rows, px === null ? null : pxToPt(px)).catch(() => undefined); }} merges={merges}
          onEdit={commit} onEditMany={commitMany} onClear={clear} onUndo={undo} onRedo={redo}
          onPaste={paste} onClipboardProblem={clipboardProblem} onCopied={onCopied} onPasteText={onPasteText}
          hidden={hiddenRows}
          filter={filterSpec ? { row: filterSpec.range.r0, c0: filterSpec.range.c0, c1: filterSpec.range.c1,
            active: new Set(Object.keys(filterSpec.columns).map(Number)) } : undefined}
          onFilterOpen={filterSpec && !filterSpec.locked ? (c, anchor) => setMenu({ c, anchor }) : undefined}
          renderOverlay={(place, locate) => (
            <>
            <ChartLayer excel={shownExcel} mine={placedHere} pivots={objects.pivots} rtl={sheet.rtl} locate={locate} version={version}
              selected={chartSel} onSelect={(id) => { setChartSel(id); setBoxSel(null); }} onContext={onChartContext}
              onMove={(spec, pl) => moveChart(spec, pl)} onPivot={setPivotOpen} />
            {sheetComments.map((cm) => {
              const at = locate(cm.r, cm.c + 1);
              return at ? (
                <button key={`${cm.r}:${cm.c}`} type="button" className="gv-cmark" aria-label={t("fx.comments")}
                  title={`${cm.author ? `${cm.author}: ` : ""}${cm.text}`}
                  style={{ insetBlockStart: at.top, insetInlineStart: at.start - 9 }} onClick={() => setPanel("fileextras")} />
              ) : null;
            })}
            <SparklineLayer items={sparks.items} rtl={sheet.rtl} place={place} locate={locate} cellAt={(r, c) => (void version, cache.getCell(r, c).cell)} />
            <ShapeLayer shapes={shapeList.shapes} rtl={sheet.rtl} selected={shapeSel} place={place} onSelect={(id) => { setShapeSel(id); if (id) { setBoxSel(null); setChartSel(null); } }}
              onChange={(next) => void shapeList.save(next)} />
            <TextBoxLayer boxes={textBoxes} rtl={sheet.rtl} selected={boxSel} place={place} onSelect={setBoxSel} onChange={saveBoxes}
              onContext={onBoxContext} typingRequest={typingReq} />
            </>
          )}
          editText={(r, c, raw) => priceLinks.get(`${r}:${c}`)?.url ?? raw}
          cellMark={(r, c, text) => { const k = checkRuleAt(rules, r, c); return k ? `${checkGlyph(k, text)} ` : ""; }}
          onToggleCell={(r, c) => toggleCheck(r, c)}
          hasPicker={(r, c) => !checkRuleAt(rules, r, c) && r === active.r && c === active.c && !!activeRule && activeRule.show_dropdown !== false && !!listOptions && listOptions.length > 0}
          onPickerOpen={(_r, _c, anchor) => setPick(anchor)} />
        {pick && listOptions ? (
          <PickMenu anchor={pick} options={listOptions} value={raw} label={t("validation.pick")}
            onPick={(o) => { setPick(null); commit(active.r, active.c, o); gridRef.current?.focus(); }}
            onClose={(refocus) => { setPick(null); if (refocus) gridRef.current?.focus(); }} />
        ) : null}
        {filterSpec?.locked ? <p className="muted" role="note">{t("filter.locked")}</p> : null}
        {menu && filterSpec ? (
          <FilterMenu workbookId={editor.workbookId} sheetId={sheet.id} col={menu.c} anchor={menu.anchor}
            filtered={String(menu.c) in filterSpec.columns} onApply={(crit) => applyColumn(menu.c, crit)}
            onClose={() => setMenu(null)} />
        ) : null}
      </div>
      <div className="wbs-status" role="status" aria-label={t("shell.statusBar")}>
        <span />
        {multi && sum.count > 0 ? (
          <span>
            {t("status.summary", {
              count: formatNumber(sum.count, digits, 0),
              sum: formatNumber(sum.sum, digits, 6),
              avg: sum.average === null ? "—" : formatNumber(sum.average, digits, 6),
            })}
            {sum.partial ? ` · ${t("status.partial")}` : ""}
          </span>
        ) : null}
      </div>
    </>
  );
}

/**
 * The value bar above the grid: shows the active cell as typed (formula text if it has one) and
 * edits it. Enter saves, Escape puts the old text back, leaving the box saves too. It is keyed by
 * the active cell, so moving the cursor always starts from that cell's content.
 */
function ValueBar({ raw, label, onCommit }: { raw: string; label: string; onCommit: (text: string) => void }) {
  const [draft, setDraft] = useState<string | null>(null);
  const cancelled = useRef(false);
  return (
    <input className="wbs-value" value={draft ?? raw} dir="auto" aria-label={label}
      onFocus={() => {
        cancelled.current = false;
        setDraft(raw);
      }}
      onChange={(e) => setDraft(e.target.value)}
      onBlur={() => {
        // every way of leaving the box ends here, so a change is saved exactly once
        if (!cancelled.current && draft !== null && draft !== raw) onCommit(draft);
        setDraft(null);
      }}
      onKeyDown={(e) => {
        if (e.nativeEvent.isComposing) return;
        if (e.key === "Enter") {
          e.preventDefault();
          e.currentTarget.blur();
        } else if (e.key === "Escape") {
          e.preventDefault();
          cancelled.current = true;
          e.currentTarget.blur();
        }
      }} />
  );
}
