"""Explain a cell (contract 0.10.0): the formula's functions and references and, for an error, the likely reasons.

Read only and rule based. The formula is parsed (not evaluated again); what the references hold is read through
`Engine.get_cells`, the same way Find reads the sheet, so lazy sheets are only materialised where the explanation looks.
A cause is a stable key plus short facts; the screen turns it into a sentence. When no rule recognises the error the cause
list is empty, never a guess.
"""
from __future__ import annotations

import re
from typing import TYPE_CHECKING

from gridora_contracts.models import (
    BoolValue,
    Cell,
    CellExplanation,
    CellValue,
    DateValue,
    ErrValue,
    ExplainCause,
    ExplainRef,
    NumValue,
    StrValue,
    Window,
)
from gridora_contracts.persian import fold_text

from .formula.functions import REGISTRY
from .formula.parser import (
    Binary,
    Err,
    FormulaSyntaxError,
    Func,
    Name,
    Node,
    Ref,
    parse,
    walk,
)

if TYPE_CHECKING:
    from gridora_contracts.protocols import WorkbookHandle

    from .engine import GridoraEngine

MAX_REF_CELLS = 200          # a range is summarised over at most this many cells
MAX_REFS = 40                # references listed
MAX_DEPTH = 6                # how far an error is followed to the cell that started it
LOOKUPS = {"VLOOKUP": (0, 1), "HLOOKUP": (0, 1), "XLOOKUP": (0, 1), "MATCH": (0, 1), "XMATCH": (0, 1), "LOOKUP": (0, 1)}
ARITH = {"+", "-", "*", "/", "^"}
_NUMBER_LIKE = re.compile(r"^[+-]?[\d.,\u066b\u066c\u060c]+%?$")
_SPECIAL_NAMES = {"TRUE", "FALSE"}


def _kind(v: CellValue | None) -> str:
    if v is None:
        return "blank"
    if isinstance(v, StrValue):
        return "blank" if v.s == "" else "text"
    if isinstance(v, ErrValue):
        return "error"
    return "number" if isinstance(v, (NumValue, DateValue, BoolValue)) else "blank"


def _number_like_text(s: str) -> str | None:
    """Why a text cannot be read as a number although it looks like one: 'spaces', 'digits' (Persian/Arabic) or
    'separator' (thousands/decimal sign of another style); None when it is not number-like at all."""
    t = s.strip()
    if not t:
        return None
    folded = fold_text(t)
    core = folded.replace("\u00a0", "").replace(" ", "")
    if not _NUMBER_LIKE.match(core):
        return None
    if t != s or "\u00a0" in s or " " in s.strip():
        return "spaces"
    if folded != t:
        return "digits"
    return "separator"


class _Reader:
    def __init__(self, engine: GridoraEngine, wb: WorkbookHandle, sheet_id: str) -> None:
        self.engine, self.wb, self.home = engine, wb, sheet_id
        self._names: dict[str, str] | None = None

    def sheet_id(self, name: str | None) -> str | None:
        if name is None:
            return self.home
        if self._names is None:
            state = self.engine._state(self.wb)
            self._names = {s.name.casefold(): s.id for s in state.sheets}
        return self._names.get(name.casefold())

    def cells(self, ref: Ref, sid: str) -> list[list[Cell | None]]:
        rows = min(ref.r1 - ref.r0 + 1, MAX_REF_CELLS)
        cols = min(ref.c1 - ref.c0 + 1, MAX_REF_CELLS)
        win = self.engine.get_cells(self.wb, sid, Window(row0=ref.r0, col0=ref.c0, rows=max(rows, 1), cols=max(cols, 1)))
        grid: list[list[Cell | None]] = [[None] * cols for _ in range(rows)]
        for cell in win.cells:
            rr, cc = cell.r - ref.r0, cell.c - ref.c0
            if 0 <= rr < rows and 0 <= cc < cols:
                grid[rr][cc] = cell
        return grid

    def value(self, sid: str, r: int, c: int) -> CellValue | None:
        grid = self.cells(Ref(None, r, c, r, c), sid)
        cell = grid[0][0]
        return cell.v if cell else None


def _is_single(ref: Ref) -> bool:
    return ref.r0 == ref.r1 and ref.c0 == ref.c1 and not ref.full_col and not ref.full_row


def explain_cell(engine: GridoraEngine, wb: WorkbookHandle, sheet_id: str, r: int, c: int) -> CellExplanation:
    reader = _Reader(engine, wb, sheet_id)
    win = engine.get_cells(wb, sheet_id, Window(row0=r, col0=c, rows=1, cols=1))
    cell = next((x for x in win.cells if x.r == r and x.c == c), None)
    out = CellExplanation(sheet_id=sheet_id, r=r, c=c, formula=cell.f if cell else None, value=cell.v if cell else None)
    if cell is not None and isinstance(cell.v, ErrValue):
        out.error = cell.v.e
    if not out.formula:
        out.causes = _cause_without_formula(out)
        return out
    try:
        tree = parse(out.formula.lstrip("="))
    except FormulaSyntaxError:
        out.causes = [ExplainCause(kind="syntax")] if out.error else []
        return out
    nodes = list(walk(tree))
    out.functions = list(dict.fromkeys(n.name.upper() for n in nodes if isinstance(n, Func)))
    refs: list[tuple[Ref, str]] = []
    for n in nodes:
        if isinstance(n, Ref):
            sid = reader.sheet_id(n.sheet)
            if sid is not None:
                refs.append((n, sid))
    for ref, sid in refs[:MAX_REFS]:
        out.references.append(_summary(reader, ref, sid, sheet_id))
    if out.error:
        out.causes = _causes(reader, engine, wb, tree, nodes, refs, out, sheet_id, MAX_DEPTH)
    return out


def _summary(reader: _Reader, ref: Ref, sid: str, home: str) -> ExplainRef:
    grid = reader.cells(ref, sid)
    info = ExplainRef(sheet_id=None if sid == home else sid, r0=ref.r0, c0=ref.c0, r1=ref.r1, c1=ref.c1,
                      cells=(ref.r1 - ref.r0 + 1) * (ref.c1 - ref.c0 + 1))
    for row in grid:
        for cell in row:
            k = _kind(cell.v if cell else None)
            if k == "blank":
                info.blanks += 1
            elif k == "number":
                info.numbers += 1
            elif k == "text":
                info.texts += 1
            else:
                info.errors += 1
    if _is_single(ref):
        info.value = grid[0][0].v if grid and grid[0] and grid[0][0] else None
    return info


def _cause_without_formula(out: CellExplanation) -> list[ExplainCause]:
    return [ExplainCause(kind="typed_error", detail={"error": out.error})] if out.error else []


def _causes(reader: _Reader, engine: GridoraEngine, wb: WorkbookHandle, tree: Node, nodes: list[Node],
            refs: list[tuple[Ref, str]], out: CellExplanation, home: str, depth: int) -> list[ExplainCause]:
    err = out.error or ""
    causes: list[ExplainCause] = []

    # 1) a cell this formula reads is already an error: follow it to where it started
    for ref, sid in refs:
        if not _is_single(ref):
            continue
        v = reader.value(sid, ref.r0, ref.c0)
        if isinstance(v, ErrValue):
            root = _root_error(engine, wb, sid, ref.r0, ref.c0, depth)
            causes.append(ExplainCause(kind="from_cell", sheet_id=None if root[0] == home else root[0], r=root[1], c=root[2],
                                       detail={"error": v.e}))
    if causes:
        return causes[:3]

    if err == "#REF!" and any(isinstance(n, Err) and n.code.upper() == "#REF!" for n in nodes):
        return [ExplainCause(kind="ref_deleted")]
    if err == "#NAME?":
        for n in nodes:
            if isinstance(n, Func) and n.name.upper() not in REGISTRY:
                causes.append(ExplainCause(kind="unknown_function", detail={"function": n.name.upper()}))
            elif isinstance(n, Name) and n.name.upper() not in _SPECIAL_NAMES and not _defined(engine, wb, n.name):
                causes.append(ExplainCause(kind="unknown_name", detail={"name": n.name}))
        return causes[:3]
    if err == "#DIV/0!":
        causes += _division(reader, nodes, home)
        if not causes:
            for n in nodes:
                if isinstance(n, Func) and n.name.upper() in {"AVERAGE", "MEDIAN", "MODE", "STDEV", "AVERAGEIF"}:
                    causes.append(ExplainCause(kind="empty_range", detail={"function": n.name.upper()}))
                    break
        return causes[:3]
    if err == "#VALUE!":
        return _text_in_math(reader, nodes, home)[:3]
    if err == "#N/A":
        return _lookups(reader, nodes)[:3]
    if err == "#SPILL!":
        return [ExplainCause(kind="blocked_spill")]
    if err == "#NUM!":
        return [ExplainCause(kind="bad_number")]
    if err == "#NULL!":
        return [ExplainCause(kind="bad_intersection")]
    return []


def _defined(engine: GridoraEngine, wb: WorkbookHandle, name: str) -> bool:
    state = engine._state(wb)
    return any(getattr(d, "name", "").casefold() == name.casefold() for d in state.defined_names)


def _root_error(engine: GridoraEngine, wb: WorkbookHandle, sid: str, r: int, c: int, depth: int) -> tuple[str, int, int]:
    """Follow single-cell references that are errors until a cell whose formula reads no error cell: where it started."""
    cur = (sid, r, c)
    for _ in range(depth):
        ex = explain_cell_shallow(engine, wb, cur[0], cur[1], cur[2])
        if ex is None:
            break
        cur = ex
    return cur


def explain_cell_shallow(engine: GridoraEngine, wb: WorkbookHandle, sid: str, r: int, c: int) -> tuple[str, int, int] | None:
    """The next error cell a formula cell reads, or None when this cell is the start."""
    reader = _Reader(engine, wb, sid)
    win = engine.get_cells(wb, sid, Window(row0=r, col0=c, rows=1, cols=1))
    cell = next((x for x in win.cells if x.r == r and x.c == c), None)
    if cell is None or not cell.f:
        return None
    try:
        tree = parse(cell.f.lstrip("="))
    except FormulaSyntaxError:
        return None
    for n in walk(tree):
        if isinstance(n, Ref) and _is_single(n):
            target = reader.sheet_id(n.sheet)
            if target is not None and isinstance(reader.value(target, n.r0, n.c0), ErrValue):
                return (target, n.r0, n.c0)
    return None


def _division(reader: _Reader, nodes: list[Node], home: str) -> list[ExplainCause]:
    out = []
    for n in nodes:
        if isinstance(n, Binary) and n.op == "/" and isinstance(n.b, Ref) and _is_single(n.b):
            sid = reader.sheet_id(n.b.sheet)
            if sid is None:
                continue
            v = reader.value(sid, n.b.r0, n.b.c0)
            k = _kind(v)
            if k == "blank" or (isinstance(v, NumValue) and v.n == 0):
                out.append(ExplainCause(kind="div_blank" if k == "blank" else "div_zero",
                                        sheet_id=None if sid == home else sid, r=n.b.r0, c=n.b.c0))
    return out


def _text_in_math(reader: _Reader, nodes: list[Node], home: str) -> list[ExplainCause]:
    out = []
    for n in nodes:
        if not (isinstance(n, Binary) and n.op in ARITH):
            continue
        for side in (n.a, n.b):
            if isinstance(side, Ref) and _is_single(side):
                sid = reader.sheet_id(side.sheet)
                if sid is None:
                    continue
                v = reader.value(sid, side.r0, side.c0)
                if isinstance(v, StrValue) and v.s.strip():
                    why = _number_like_text(v.s)
                    out.append(ExplainCause(kind="text_number" if why else "text_in_math", sheet_id=None if sid == home else sid,
                                            r=side.r0, c=side.c0, detail={"why": why or "text"}))
    return out


def _lookups(reader: _Reader, nodes: list[Node]) -> list[ExplainCause]:
    out = []
    for n in nodes:
        if not (isinstance(n, Func) and n.name.upper() in LOOKUPS and len(n.args) >= 2):
            continue
        fname = n.name.upper()
        key_node, arr_node = n.args[0], n.args[1]
        if not (isinstance(key_node, Ref) and _is_single(key_node) and isinstance(arr_node, Ref)):
            continue
        ksid, asid = reader.sheet_id(key_node.sheet), reader.sheet_id(arr_node.sheet)
        if ksid is None or asid is None:
            continue
        key = reader.value(ksid, key_node.r0, key_node.c0)
        arr = arr_node
        if fname in {"VLOOKUP"}:
            arr = Ref(arr_node.sheet, arr_node.r0, arr_node.c0, arr_node.r1, arr_node.c0)
        elif fname == "HLOOKUP":
            arr = Ref(arr_node.sheet, arr_node.r0, arr_node.c0, arr_node.r0, arr_node.c1)
        pool = [cell.v for row in reader.cells(arr, asid) for cell in row if cell is not None and cell.v is not None]
        out.append(_lookup_cause(fname, key, pool, key_node))
    return [c for c in out if c is not None]


def _text(v: CellValue | None) -> str | None:
    if isinstance(v, StrValue):
        return v.s
    return None


def _lookup_cause(fname: str, key: CellValue | None, pool: list[CellValue], key_ref: Ref) -> ExplainCause:
    where = {"r": key_ref.r0, "c": key_ref.c0, "detail": {"function": fname}}
    ks = _text(key)
    texts = [t for t in (_text(v) for v in pool) if t is not None]
    nums = [v.n for v in pool if isinstance(v, NumValue)]
    if ks is not None:
        folded = {fold_text(t) for t in texts}
        edge_space = ks.strip() != ks or "\u00a0" in ks
        if (edge_space and (ks.strip() in texts or fold_text(ks.strip()) in folded)) or any(t != ks and t.strip() == ks for t in texts):
            return ExplainCause(kind="lookup_space", **where)
        if fold_text(ks) in folded and ks not in texts:
            return ExplainCause(kind="lookup_variant", **where)
        if _number_like_text(ks) is not None and _as_float(ks) in nums:
            return ExplainCause(kind="lookup_type", **where)
    elif isinstance(key, NumValue) and any(_number_like_text(t) is not None and _as_float(t) == key.n for t in texts):
        return ExplainCause(kind="lookup_type", **where)
    return ExplainCause(kind="lookup_missing", **where)


def _as_float(s: str) -> float | None:
    try:
        return float(fold_text(s.strip()).replace(",", ""))
    except ValueError:
        return None
