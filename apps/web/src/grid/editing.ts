// Everything that changes cells from the web app: edit, undo, redo. One editor per workbook.
// Requests are strictly serialized (each one needs the previous one's history seq as `base_seq`),
// and what the server returns (`cells` and `others`) is applied to the block caches of the
// sheets it belongs to, so the screen shows exactly what the engine computed.
import type {
  Cell, CellEdit, CellEditRequest, CellsChangedResult, DataTable, HistoryEntry, Job, Operation, OperationRequest, TableCreatedResult,
} from "@contracts";
import { api, ApiError } from "@/api/client";
import { BlockCache } from "./block-cache";
import type { DataSource } from "./datasource";
import {
  afterEdit,
  afterRedo,
  afterUndo,
  canRedo,
  canUndo,
  emptyHistory,
  fromEntries,
  headOf,
  type HistoryState,
} from "./history";
import type { RangeBounds } from "./selection";

/** The API accepts this many edits in one request (one request = one undo step). */
export const MAX_EDITS = 50_000;
const HISTORY_PAGE = 100;
const HISTORY_MAX_PAGES = 50;
/** An operation job is polled for about ten minutes at most. */
const JOB_POLLS = 400;

/** One block cache per sheet, kept while the workbook is open so switching tabs does not refetch. */
export class SheetCaches {
  private readonly map = new Map<string, BlockCache>();

  get(sheetId: string, source: DataSource): BlockCache {
    const have = this.map.get(sheetId);
    if (have) {
      have.setSource(source); // the sheet may have grown
      return have;
    }
    const made = new BlockCache(source);
    this.map.set(sheetId, made);
    return made;
  }

  patch(sheetId: string, cells: Cell[]): void {
    this.map.get(sheetId)?.patch(cells); // a sheet nobody has opened has nothing to update
  }

  refreshAll(): void {
    this.map.forEach((c) => c.refresh());
  }

  dispose(): void {
    this.map.forEach((c) => c.invalidate());
  }
}

export interface EditorSnapshot {
  canUndo: boolean;
  canRedo: boolean;
  /** requests that are queued or running */
  pending: number;
  /** the last request failed and nothing has succeeded since */
  failed: boolean;
  /** the document was changed elsewhere: the last change was NOT saved and the screen was reloaded */
  conflict: boolean;
}

const INITIAL: EditorSnapshot = { canUndo: false, canRedo: false, pending: 0, failed: false, conflict: false };

export class WorkbookEditor {
  readonly caches = new SheetCaches();
  private history: HistoryState = emptyHistory;
  private loaded: Promise<void> | null = null;
  private tail: Promise<unknown> = Promise.resolve();
  private pending = 0;
  private failed = false;
  private conflict = false;
  private snap: EditorSnapshot = INITIAL;
  private listeners = new Set<() => void>();

  /** `onChanged` runs after every successful change (the page refetches sheet sizes there). */
  constructor(
    readonly workbookId: string,
    private readonly onChanged: () => void = () => {},
  ) {}

  /** Set by the page: the lists laid over sheets (shapes, text boxes, sparklines) may have changed on the server. */
  private listsChanged: () => void = () => {};
  watchLists(fn: () => void): void {
    this.listsChanged = fn;
  }

  /** Saves that wait a moment for the user to finish (dragging, typing); undo sends them first. */
  private readonly waiting = new Map<string, { timer: ReturnType<typeof setTimeout>; run: () => void }>();
  defer(key: string, ms: number, run: () => void): void {
    clearTimeout(this.waiting.get(key)?.timer);
    const fire = () => {
      this.waiting.delete(key);
      run();
    };
    this.waiting.set(key, { timer: setTimeout(fire, ms), run: fire });
  }
  flush(): void {
    [...this.waiting.values()].forEach((w) => {
      clearTimeout(w.timer);
      w.run();
    });
  }

  /**
   * Saves a list that lies over a sheet. In the same queue as cell edits, because it makes a history
   * entry too. `done` runs before the next queued request starts.
   */
  saveList<T extends { history_entry?: HistoryEntry | null }>(
    path: string, body: (baseSeq: number) => unknown, done: (res: T) => void,
  ): Promise<void> {
    return this.enqueue(async () => {
      try {
        await this.load();
        const res = await api.put<T>(path, body(headOf(this.history)));
        done(res);
        if (res?.history_entry) {
          this.history = afterEdit(this.history, res.history_entry.seq);
          this.publish();
          this.onChanged();
        }
      } catch (e) {
        await this.resync(e);
        throw e;
      }
    });
  }

  /** Set by the page: told which cells a successful edit wrote (pivots refresh when their source changes). */
  private edited: ((sheetId: string, edits: readonly CellEdit[]) => void) | null = null;
  watchEdits(fn: ((sheetId: string, edits: readonly CellEdit[]) => void) | null): void {
    this.edited = fn;
  }

  subscribe = (fn: () => void): (() => void) => {
    this.listeners.add(fn);
    return () => this.listeners.delete(fn);
  };
  getSnapshot = (): EditorSnapshot => this.snap;

  private publish(): void {
    const next: EditorSnapshot = {
      canUndo: canUndo(this.history),
      canRedo: canRedo(this.history),
      pending: this.pending,
      failed: this.failed,
      conflict: this.conflict,
    };
    const s = this.snap;
    if (
      s.canUndo === next.canUndo && s.canRedo === next.canRedo && s.pending === next.pending &&
      s.failed === next.failed && s.conflict === next.conflict
    ) return;
    this.snap = next;
    this.listeners.forEach((l) => l());
  }

  /** Reads the history once so undo/redo start in the right state and `base_seq` is known. */
  load(): Promise<void> {
    this.loaded ??= this.readHistory().catch((e: unknown) => {
      this.loaded = null; // try again on the next request
      throw e;
    });
    return this.loaded;
  }

  private async readHistory(): Promise<void> {
    // Newest first. Undone entries are always the newest ones, so the first applied entry ends
    // the search; a document that was never undone costs one request.
    const entries: HistoryEntry[] = [];
    let cursor: string | undefined;
    for (let page = 0; page < HISTORY_MAX_PAGES; page++) {
      const got = await api.get<HistoryEntry[]>(`/documents/${this.workbookId}/history`, {
        query: { limit: HISTORY_PAGE, cursor },
      });
      entries.push(...got);
      const last = got[got.length - 1];
      if (got.length < HISTORY_PAGE || !last) break;
      if (got.some((e) => !e.undone)) break; // found the head
      cursor = String(last.seq);
    }
    this.history = fromEntries(entries);
    this.publish();
  }

  private enqueue<T>(job: () => Promise<T>): Promise<T> {
    this.pending++;
    this.publish();
    const run = this.tail.then(job, job);
    this.tail = run.catch(() => undefined);
    return run.then(
      (v) => {
        this.pending--;
        this.failed = false;
        this.conflict = false;
        this.publish();
        return v;
      },
      (e: unknown) => {
        this.pending--;
        this.failed = true;
        this.publish();
        throw e;
      },
    );
  }

  private apply(res: CellsChangedResult): void {
    this.caches.patch(res.sheet_id, res.cells);
    for (const o of res.others ?? []) this.caches.patch(o.sheet_id, o.cells);
    // A table or structure change, or one that changed no value at all (merging empty cells, a row height):
    // the screen must still read the sheet's merges, sizes and rules again.
    const touched = res.cells.length > 0 || (res.others ?? []).some((o) => o.cells.length > 0);
    if (res.history_entry.delta.kind !== "cell_patch" || !touched) this.caches.refreshAll();
    if (res.history_entry.delta.kind === "sheet_structure") this.listsChanged(); // boxes, sparklines, charts moved
  }

  /** Something went wrong in a way that may have left the screen out of date: start from the server. */
  private async resync(e: unknown): Promise<void> {
    if (e instanceof ApiError && (e.code === "version_conflict" || e.code === "operation_conflict")) {
      if (e.code === "version_conflict") this.conflict = true; // shown as a banner until dismissed
      this.loaded = null;
      this.caches.refreshAll();
      this.listsChanged();
      try {
        await this.load();
      } catch {
        /* the next request tries again */
      }
    }
  }

  /** Several cells, one history entry. */
  edit(sheetId: string, edits: CellEdit[]): Promise<void> {
    if (edits.length === 0) return Promise.resolve();
    if (edits.length > MAX_EDITS) return Promise.reject(new RangeError("too many edits"));
    return this.enqueue(async () => {
      try {
        await this.load();
        const body: CellEditRequest = { base_seq: headOf(this.history), edits };
        const res = await api.patch<CellsChangedResult>(
          `/workbooks/${this.workbookId}/sheets/${sheetId}/cells`,
          body,
        );
        this.history = afterEdit(this.history, res.history_entry.seq);
        this.apply(res);
        this.onChanged();
        this.edited?.(sheetId, edits);
      } catch (e) {
        await this.resync(e);
        throw e;
      }
    });
  }

  /** Clears every cell of one range, or of several ranges picked with Ctrl (one history entry for all of them). */
  clear(sheetId: string, b: RangeBounds | RangeBounds[], skipRow?: (r: number) => boolean): Promise<void> {
    const edits: CellEdit[] = [];
    const seen = new Set<string>();
    let area = 0;
    for (const one of Array.isArray(b) ? b : [b]) {
      area += (one.r1 - one.r0 + 1) * (one.c1 - one.c0 + 1);
      if (area > MAX_EDITS) return Promise.reject(new RangeError("range too large"));
      for (let r = one.r0; r <= one.r1; r++) {
        if (skipRow?.(r)) continue; // rows a filter hides keep their cells
        for (let c = one.c0; c <= one.c1; c++) {
          const key = `${r}:${c}`;
          if (!seen.has(key)) {
            seen.add(key);
            edits.push({ r, c });
          }
        }
      }
    }
    return edits.length ? this.edit(sheetId, edits) : Promise.resolve();
  }

  undo(): Promise<void> {
    return this.step("undo");
  }
  redo(): Promise<void> {
    return this.step("redo");
  }

  private step(kind: "undo" | "redo"): Promise<void> {
    this.flush(); // what was just dragged or typed is saved first, so it is what gets undone
    return this.enqueue(async () => {
      try {
        await this.load();
        if (kind === "undo" ? !canUndo(this.history) : !canRedo(this.history)) return;
        const res = await api.post<CellsChangedResult>(`/documents/${this.workbookId}/${kind}`, undefined, {
          query: { base_seq: headOf(this.history) },
        });
        const seq = res.history_entry.seq;
        this.history = kind === "undo" ? afterUndo(this.history, seq) : afterRedo(this.history, seq);
        const d = res.history_entry.delta;
        // a list changed without cells, or a sort that took sparklines with it
        if (d.kind === "page_items" || d.kind === "sheet_structure" || (d.kind === "cell_patch" && d.sidecars?.length)) this.listsChanged();
        else this.apply(res);
        this.onChanged();
      } catch (e) {
        await this.resync(e);
        throw e;
      }
    });
  }

  /**
   * Applies a data operation (sort, remove duplicates, ...) to a range: one history entry. The server
   * answers at once for a quick operation, or with a job that is polled until it ends.
   */
  operate(operation: Operation, confirmDestructive: boolean): Promise<DataTable | null> {
    return this.enqueue(async () => {
      try {
        await this.load();
        const body: OperationRequest = { base_seq: headOf(this.history), operation, confirm_destructive: confirmDestructive };
        const res = await api.post<CellsChangedResult | TableCreatedResult | Job>(`/documents/${this.workbookId}/operations`, body);
        if ("table" in res) return res.table; // the result is a new Data Table; the sheet and its history are untouched
        if ("history_entry" in res) {
          this.history = afterEdit(this.history, res.history_entry.seq);
          this.apply(res);
        } else {
          await this.waitForJob(res.id);
          this.loaded = null;
          this.caches.refreshAll();
          await this.load();
        }
        this.onChanged();
        return null;
      } catch (e) {
        await this.resync(e);
        throw e;
      }
    });
  }

  /**
   * Any server write that takes the history head as `base_seq` and answers with the changed cells or
   * a job (operations, saved tools, a Data Table written into the sheet): one queue, one resync rule.
   */
  write(path: string, body: (baseSeq: number) => unknown, method: "POST" | "PUT" = "POST"): Promise<void> {
    return this.writeResult(path, body, method).then(() => undefined);
  }

  /** `write` that also hands back the changed cells' answer (null when a job did the work). */
  writeResult(path: string, body: (baseSeq: number) => unknown, method: "POST" | "PUT" = "POST"): Promise<CellsChangedResult | null> {
    return this.enqueue(async () => {
      try {
        await this.load();
        const send = method === "PUT" ? api.put : api.post;
        const res = await send<CellsChangedResult | Job>(path, body(headOf(this.history)));
        if ("history_entry" in res) {
          this.history = afterEdit(this.history, res.history_entry.seq);
          this.apply(res);
          this.onChanged();
          return res;
        }
        await this.waitForJob(res.id);
        this.loaded = null; // the job wrote history entries of its own: read them
        this.caches.refreshAll();
        this.listsChanged(); // a sort job may have moved sparklines with their rows
        await this.load();
        this.onChanged();
        return null;
      } catch (e) {
        await this.resync(e);
        throw e;
      }
    });
  }

  /**
   * Like `write`, for answers that wrap the changed cells next to something of their own
   * (`{ result: CellsChangedResult | null, ... }`): the cells are applied, the whole answer is returned.
   */
  writeWrapped<T extends { result: CellsChangedResult | null }>(path: string, body: (baseSeq: number) => unknown, method: "POST" | "PUT" = "POST"): Promise<T> {
    return this.enqueue(async () => {
      try {
        await this.load();
        const send = method === "PUT" ? api.put : api.post;
        const res = await send<T>(path, body(headOf(this.history)));
        if (res.result) {
          this.history = afterEdit(this.history, res.result.history_entry.seq);
          this.apply(res.result);
        }
        this.onChanged();
        return res;
      } catch (e) {
        await this.resync(e);
        throw e;
      }
    });
  }

  private async waitForJob(id: string): Promise<void> {
    for (let i = 0; i < JOB_POLLS; i++) {
      const job = await api.get<Job>(`/jobs/${id}`);
      if (job.status === "succeeded") return;
      if (job.status === "failed") {
        throw new ApiError({
          code: job.error?.code ?? "internal_error",
          message: job.error?.message ?? "operation failed",
          status: 0,
          details: job.error?.details,
        });
      }
      await new Promise((resolve) => setTimeout(resolve, Math.min(2000, 300 + 100 * i)));
    }
    throw new ApiError({ code: "internal_error", message: "operation timed out", status: 0 });
  }

  dismissConflict(): void {
    this.conflict = false;
    this.publish();
  }

  dispose(): void {
    this.flush(); // leaving the page must not lose the last drag
    this.caches.dispose();
  }
}
