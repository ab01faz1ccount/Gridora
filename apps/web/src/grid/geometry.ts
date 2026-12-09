// Pure index <-> pixel math for the virtualized grid. No DOM here, so it is unit-tested at 100k
// and 1M rows. Browsers cap the height of a scrollable element (measured in Firefox 160: 10,000,000 px
// lays out, 30,000,000 px does not), so the vertical scroll range is capped and scaled.

/** Largest scroll proxy height used. Safe for Firefox (~17.9M px) and Chrome (~33.5M px). */
export const MAX_PROXY_PX = 10_000_000;

export interface Axis {
  readonly count: number;
  readonly total: number;
  size(i: number): number;
  offset(i: number): number;
  /** Index of the item containing `offset` (clamped to [0, count-1]). */
  indexAt(offset: number): number;
}

export function uniformAxis(count: number, size: number): Axis {
  return {
    count,
    total: count * size,
    size: () => size,
    offset: (i) => i * size,
    indexAt: (o) => (count === 0 ? 0 : Math.min(count - 1, Math.max(0, Math.floor(o / size)))),
  };
}

/** Merges runs [a, b] (inclusive) of hidden rows into sorted, disjoint runs inside [0, count). */
export function normalizeRuns(runs: ReadonlyArray<readonly [number, number]>, count: number): [number, number][] {
  const sorted = runs
    .map(([a, b]): [number, number] => [Math.max(0, a), Math.min(count - 1, b)])
    .filter(([a, b]) => a <= b)
    .sort((x, y) => x[0] - y[0]);
  const out: [number, number][] = [];
  for (const [a, b] of sorted) {
    const last = out[out.length - 1];
    if (last && a <= last[1] + 1) last[1] = Math.max(last[1], b);
    else out.push([a, b]);
  }
  return out;
}

export interface HiddenAxis extends Axis {
  isHidden(i: number): boolean;
  /** The nearest shown row at or after (dir 1) / before (dir -1) `i`; -1 when there is none. */
  shown(i: number, dir: 1 | -1): number;
}

/** Uniform rows, some hidden (a filter hides rows): hidden ones take no height, and indexAt never returns one. */
export function hiddenAxis(count: number, size: number, runs: ReadonlyArray<readonly [number, number]>): HiddenAxis {
  const r = normalizeRuns(runs, count);
  // hiddenBefore[k] = rows hidden before run k starts
  const before: number[] = [];
  let acc = 0;
  for (const [a, b] of r) {
    before.push(acc);
    acc += b - a + 1;
  }
  const runAt = (i: number): number => {
    let lo = 0;
    let hi = r.length - 1;
    let found = -1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (r[mid]![0] <= i) {
        found = mid;
        lo = mid + 1;
      } else hi = mid - 1;
    }
    return found;
  };
  const isHidden = (i: number): boolean => {
    const k = runAt(i);
    return k >= 0 && i <= r[k]![1];
  };
  /** Rows hidden strictly before row i (a hidden row counts those before its own run, plus itself up to i). */
  const hiddenBefore = (i: number): number => {
    const k = runAt(i);
    if (k < 0) return 0;
    const [a, b] = r[k]!;
    return before[k]! + (i > b ? b - a + 1 : i - a);
  };
  const shownCount = count - acc;
  const shown = (i: number, dir: 1 | -1): number => {
    let x = Math.min(Math.max(i, 0), count - 1);
    if (count === 0) return -1;
    const k = runAt(x);
    if (k >= 0 && x <= r[k]![1]) x = dir === 1 ? r[k]![1] + 1 : r[k]![0] - 1;
    return x < 0 || x >= count ? -1 : x;
  };
  return {
    count,
    total: shownCount * size,
    isHidden,
    shown,
    size: (i) => (isHidden(i) ? 0 : size),
    offset: (i) => (Math.min(Math.max(i, 0), count) - hiddenBefore(Math.min(Math.max(i, 0), count))) * size,
    indexAt: (o) => {
      if (count === 0 || shownCount === 0) return 0;
      // the n-th shown row: walk the runs
      let n = Math.min(shownCount - 1, Math.max(0, Math.floor(o / size)));
      let idx = n;
      for (let k = 0; k < r.length; k++) {
        const [a, b] = r[k]!;
        if (idx >= a) idx += b - a + 1;
        else break;
      }
      n = idx;
      return Math.min(count - 1, n);
    },
  };
}

/** Rows with custom heights (px by row index), some hidden: the rows without one take `size`. With no custom
 * height this is just `hiddenAxis`. */
export function heightAxis(
  count: number, size: number, runs: ReadonlyArray<readonly [number, number]>, heights: Readonly<Record<number, number>>,
): HiddenAxis {
  const base = hiddenAxis(count, size, runs);
  const custom = Object.keys(heights).map(Number).filter((r) => r >= 0 && r < count && !base.isHidden(r));
  if (custom.length === 0) return base;
  custom.sort((a, b) => a - b);
  // extra[k] = what the custom rows before custom[k] add to (or take from) the uniform total
  const extra: number[] = [];
  let acc = 0;
  for (const r of custom) {
    extra.push(acc);
    acc += (heights[r] ?? size) - size;
  }
  const idxBefore = (i: number): number => {
    let lo = 0;
    let hi = custom.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (custom[mid]! < i) lo = mid + 1;
      else hi = mid;
    }
    return lo; // custom rows strictly before row i
  };
  const offset = (i: number): number => {
    const x = Math.min(Math.max(i, 0), count);
    const k = idxBefore(x);
    const added = k === 0 ? 0 : (extra[k - 1] ?? 0) + ((heights[custom[k - 1]!] ?? size) - size);
    return base.offset(x) + added;
  };
  const sizeAt = (i: number): number => (base.isHidden(i) ? 0 : (heights[i] ?? size));
  return {
    ...base,
    total: base.total + acc,
    size: sizeAt,
    offset,
    indexAt: (o) => {
      if (count === 0) return 0;
      let lo = 0;
      let hi = count - 1;
      while (lo < hi) {
        const mid = (lo + hi + 1) >> 1;
        if (offset(mid) <= o) lo = mid;
        else hi = mid - 1;
      }
      return base.isHidden(lo) ? base.shown(lo, -1) >= 0 ? base.shown(lo, -1) : base.shown(lo, 1) : lo;
    },
  };
}

/** Variable sizes with prefix sums (columns: up to 16,384 items). */
export function variableAxis(count: number, sizeOf: (i: number) => number): Axis {
  const prefix = new Float64Array(count + 1);
  for (let i = 0; i < count; i++) prefix[i + 1] = (prefix[i] ?? 0) + sizeOf(i);
  return {
    count,
    total: prefix[count] ?? 0,
    size: (i) => (prefix[i + 1] ?? 0) - (prefix[i] ?? 0),
    offset: (i) => prefix[Math.min(Math.max(i, 0), count)] ?? 0,
    indexAt: (o) => {
      if (count === 0) return 0;
      let lo = 0;
      let hi = count - 1;
      while (lo < hi) {
        const mid = (lo + hi + 1) >> 1;
        if ((prefix[mid] ?? 0) <= o) lo = mid;
        else hi = mid - 1;
      }
      return lo;
    },
  };
}

export interface IndexRange {
  first: number;
  last: number; // inclusive; last < first means empty
}

/** Items intersecting [start, start+viewport) plus `overscan` items on each side. */
export function visibleRange(axis: Axis, start: number, viewport: number, overscan: number): IndexRange {
  if (axis.count === 0 || viewport <= 0) return { first: 0, last: -1 };
  const first = Math.max(0, axis.indexAt(start) - overscan);
  const last = Math.min(axis.count - 1, axis.indexAt(start + viewport - 1) + overscan);
  return { first, last };
}

/**
 * Vertical scroll mapping. `contentPx` is the real height of all rows, `viewportPx` the visible
 * body height. When contentPx fits under MAX_PROXY_PX the mapping is the identity; otherwise the
 * scroller is `proxyPx` tall and scrollTop is scaled so that scrollTop = 0 shows the first row and
 * the maximum scrollTop shows the last row exactly.
 */
export interface Scroller {
  proxyPx: number;
  scale: number; // contentTop = scrollTop * scale
  scaled: boolean;
  toContent(scrollTop: number): number;
  toScroll(contentTop: number): number;
}

export function makeScroller(contentPx: number, viewportPx: number, maxProxy = MAX_PROXY_PX): Scroller {
  if (contentPx <= maxProxy || contentPx <= viewportPx) {
    return { proxyPx: contentPx, scale: 1, scaled: false, toContent: (s) => s, toScroll: (c) => c };
  }
  const proxyPx = maxProxy;
  const scale = (contentPx - viewportPx) / (proxyPx - viewportPx);
  return {
    proxyPx,
    scale,
    scaled: true,
    toContent: (s) => Math.min(Math.max(s, 0) * scale, contentPx - viewportPx),
    toScroll: (c) => Math.min(Math.max(c, 0) / scale, proxyPx - viewportPx),
  };
}

/** Column letters: 0 -> A, 25 -> Z, 26 -> AA. */
export function columnLetters(c: number): string {
  let n = c + 1;
  let out = "";
  while (n > 0) {
    const rem = (n - 1) % 26;
    out = String.fromCharCode(65 + rem) + out;
    n = Math.floor((n - 1) / 26);
  }
  return out;
}
