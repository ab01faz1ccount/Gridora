from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query, Request
from gridora_contracts import (
    ConditionalFormatEngine,
    FileExtrasEngine,
    FormulaAuditor,
    FormulaExplainer,
    MergeEngine,
    MergeMakerEngine,
    RowHeightEngine,
    SheetObjectEngine,
    ValidationEngine,
)
from gridora_contracts.models import (
    AuditResult,
    CellEditRequest,
    CellExplanation,
    CellsChangedResult,
    CellWindow,
    CompatibilityReport,
    ConditionalFormatList,
    ConditionalLook,
    DateColumn,
    DateColumns,
    ErrorDetail,
    ExcelChartSource,
    ExportRequest,
    FileExtras,
    FileRecord,
    FillRequest,
    FindMatch,
    FindResult,
    FormatRequest,
    FrozenRequest,
    Job,
    MergeList,
    MergeRequest,
    PasteFormatRequest,
    Range,
    SetCalendarRequest,
    SetConditionalFormatRequest,
    SetRowHeightsRequest,
    SetValidationRequest,
    SheetLayout,
    SheetMeta,
    SheetObjects,
    SheetOpRequest,
    StructureRequest,
    StyleInfo,
    UnmergeRequest,
    ValidationList,
    Window,
    Workbook,
)
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.envelope import Envelope, ok
from ...core.errors import DomainError
from ...db.models import JobRow, StoredFile, WorkbookRow
from ...db.repos.owned import get_owned
from ...db.session import get_db
from ...services import cond_formats as cond_format_service
from ...services import exports as exports_service
from ...services import history as history_service
from ...services import row_heights as row_height_service
from ...services import validations as validation_service
from ...services import workbooks as wb_service
from ...services.auth import AuthContext
from ..deps import auth
from .jobs import job_out
from .workspaces import file_out

router = APIRouter(tags=["workbooks"])
Ctx = Annotated[AuthContext, Depends(auth)]
Db = Annotated[AsyncSession, Depends(get_db)]


@router.post("/files/{id}/open", response_model=Envelope[Workbook])
async def open_file(id: str, request: Request, ctx: Ctx, db: Db) -> Envelope[Workbook]:
    """Creates or loads the working copy; returns the Workbook (its `compat` is the report)."""
    f = await get_owned(db, StoredFile, ctx.user.id, id)
    if f.kind not in ("original", "workbook"):
        raise DomainError("bad_request", "This file cannot be opened as a workbook.")
    st = request.app.state
    row = await wb_service.import_file(
        db,
        st.services,
        st.copies,
        st.layout,
        owner_id=ctx.user.id,
        file=f,
        time_limit=st.settings.import_timeout_seconds,
    )
    return ok(request, wb_service.workbook_meta(row))


@router.get("/workbooks/{id}", response_model=Envelope[Workbook])
async def get_workbook(id: str, request: Request, ctx: Ctx, db: Db) -> Envelope[Workbook]:
    return ok(request, wb_service.workbook_meta(await get_owned(db, WorkbookRow, ctx.user.id, id)))


@router.get("/workbooks/{id}/compatibility", response_model=Envelope[CompatibilityReport])
async def get_compatibility(
    id: str, request: Request, ctx: Ctx, db: Db
) -> Envelope[CompatibilityReport]:
    wb = wb_service.workbook_meta(await get_owned(db, WorkbookRow, ctx.user.id, id))
    if wb.compat is None:
        raise DomainError("not_found", "No compatibility report is available.")
    return ok(request, wb.compat)


@router.get("/workbooks/{id}/sheets/{sheet_id}/cells", response_model=Envelope[CellWindow])
async def get_cells(
    id: str,
    sheet_id: str,
    request: Request,
    ctx: Ctx,
    db: Db,
    r0: Annotated[int, Query(ge=0)],
    c0: Annotated[int, Query(ge=0)],
    rows: Annotated[int, Query(ge=1)],
    cols: Annotated[int, Query(ge=1)],
) -> Envelope[CellWindow]:
    st = request.app.state
    cap_r, cap_c = st.settings.max_window_rows, st.settings.max_window_cols
    if rows > cap_r or cols > cap_c:  # enforced here, with the configured (possibly lower) caps
        raise DomainError(
            "validation_failed",
            f"The window is limited to {cap_r} rows x {cap_c} columns.",
        )
    row = await get_owned(db, WorkbookRow, ctx.user.id, id)
    meta = wb_service.workbook_meta(row)
    if sheet_id not in {s.id for s in meta.sheets}:
        raise DomainError("not_found")
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    window = Window(row0=r0, col0=c0, rows=rows, cols=cols)
    cw = await st.copies.call(
        entry, st.services.engine.get_cells, entry.handle, entry.to_engine(sheet_id), window
    )
    # clients only ever see the public sheet id (the engine's differs after a rebuild)
    return ok(request, cw.model_copy(update={"sheet_id": sheet_id}))


@router.patch(
    "/workbooks/{id}/sheets/{sheet_id}/cells", response_model=Envelope[CellsChangedResult]
)
async def edit_cells(
    id: str,
    sheet_id: str,
    body: CellEditRequest,
    request: Request,
    ctx: Ctx,
    db: Db,
) -> Envelope[CellsChangedResult]:
    """One request = one history entry. Atomic: it all applies or none of it does."""
    st = request.app.state
    row = await history_service.lock_workbook(db, ctx.user.id, id)  # row lock held until commit
    if sheet_id not in {s.id for s in wb_service.workbook_meta(row).sheets}:
        raise DomainError("not_found")
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    result = await history_service.apply_edits(
        db, st.services, st.copies, row, entry, sheet_id, body
    )
    return ok(request, result)


def _need_find_fill(st: Any) -> None:
    if not st.services.find_fill_available:
        raise DomainError(
            "operation_conflict",
            "This engine version does not support find and fill.",
            details=[ErrorDetail(code="engine.not_implemented", message="find_fill")],
        )


@router.get("/workbooks/{id}/sheets/{sheet_id}/find", response_model=Envelope[FindResult])
async def find_in_sheet(
    id: str,
    sheet_id: str,
    request: Request,
    ctx: Ctx,
    db: Db,
    q: Annotated[str, Query(min_length=1, max_length=500)],
    match_case: bool = False,
    whole_cell: bool = False,
    in_formulas: bool = False,
    after_row: Annotated[int | None, Query(ge=0)] = None,
    after_col: Annotated[int | None, Query(ge=0)] = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> Envelope[FindResult]:
    """Cells whose shown text contains `q`, row-major, after the given cell (Ctrl+F)."""
    st = request.app.state
    row = await get_owned(db, WorkbookRow, ctx.user.id, id)
    if sheet_id not in {s.id for s in wb_service.workbook_meta(row).sheets}:
        raise DomainError("not_found")
    _need_find_fill(st)
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    after = (
        (after_row, after_col if after_col is not None else -1) if after_row is not None else None
    )
    found, more = await st.copies.call(
        entry,
        st.services.engine.find_cells,
        entry.handle,
        entry.to_engine(sheet_id),
        q,
        match_case=match_case,
        whole_cell=whole_cell,
        in_formulas=in_formulas,
        after=after,
        limit=limit,
    )
    return ok(request, FindResult(matches=[FindMatch(r=r, c=c) for r, c in found], truncated=more))


def _need_validation(st: Any) -> None:
    if not isinstance(st.services.engine, ValidationEngine):
        raise DomainError(
            "bad_request",
            "This engine version does not support drop-down lists.",
            details=[ErrorDetail(code="engine.not_implemented", message="validation")],
        )


def _need_cond_formats(st: Any) -> None:
    if not isinstance(st.services.engine, ConditionalFormatEngine):
        raise DomainError(
            "bad_request",
            "This engine version does not support colour rules.",
            details=[ErrorDetail(code="engine.not_implemented", message="conditional_formats")],
        )


def _need_row_heights(st: Any) -> None:
    if not isinstance(st.services.engine, RowHeightEngine):
        raise DomainError(
            "bad_request",
            "This engine version does not support row heights.",
            details=[ErrorDetail(code="engine.not_implemented", message="row_heights")],
        )


@router.get("/workbooks/{id}/sheets/{sheet_id}/row-heights", response_model=Envelope[SheetLayout])
async def get_row_heights(
    id: str, sheet_id: str, request: Request, ctx: Ctx, db: Db
) -> Envelope[SheetLayout]:
    """The custom row heights of a sheet in points (rows at the default height are absent)."""
    st = request.app.state
    row = await get_owned(db, WorkbookRow, ctx.user.id, id)
    if sheet_id not in {s.id for s in wb_service.workbook_meta(row).sheets}:
        raise DomainError("not_found")
    _need_row_heights(st)
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    found = await st.copies.call(
        entry, st.services.engine.get_row_heights, entry.handle, entry.to_engine(sheet_id)
    )
    return ok(request, SheetLayout(sheet_id=sheet_id, row_heights=found))


@router.put(
    "/workbooks/{id}/sheets/{sheet_id}/row-heights", response_model=Envelope[CellsChangedResult]
)
async def set_row_heights(
    id: str, sheet_id: str, body: SetRowHeightsRequest, request: Request, ctx: Ctx, db: Db
) -> Envelope[CellsChangedResult]:
    """Give rows a custom height, or the default again (height null): one undoable history entry."""
    st = request.app.state
    row = await history_service.lock_workbook(db, ctx.user.id, id)
    if sheet_id not in {s.id for s in wb_service.workbook_meta(row).sheets}:
        raise DomainError("not_found")
    _need_row_heights(st)
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    return ok(
        request,
        await row_height_service.apply_row_heights(
            db, st.services, st.copies, row, entry, sheet_id, body
        ),
    )


@router.get(
    "/workbooks/{id}/sheets/{sheet_id}/conditional-formats",
    response_model=Envelope[ConditionalFormatList],
)
async def list_conditional_formats(
    id: str, sheet_id: str, request: Request, ctx: Ctx, db: Db
) -> Envelope[ConditionalFormatList]:
    """The conditional-format (colour) rules of a sheet, first rule first."""
    st = request.app.state
    row = await get_owned(db, WorkbookRow, ctx.user.id, id)
    if sheet_id not in {s.id for s in wb_service.workbook_meta(row).sheets}:
        raise DomainError("not_found")
    _need_cond_formats(st)
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    found = await st.copies.call(
        entry, st.services.engine.get_conditional_formats, entry.handle, entry.to_engine(sheet_id)
    )
    fixed = [
        r.model_copy(
            update={"ranges": [x.model_copy(update={"sheet_id": sheet_id}) for x in r.ranges]}
        )
        for r in found
    ]
    return ok(request, ConditionalFormatList(sheet_id=sheet_id, rules=fixed))


@router.put(
    "/workbooks/{id}/sheets/{sheet_id}/conditional-formats",
    response_model=Envelope[CellsChangedResult],
)
async def set_conditional_format(
    id: str, sheet_id: str, body: SetConditionalFormatRequest, request: Request, ctx: Ctx, db: Db
) -> Envelope[CellsChangedResult]:
    """Put a colour rule on a range (or take the rules off it): one undoable history entry."""
    st = request.app.state
    row = await history_service.lock_workbook(db, ctx.user.id, id)
    if sheet_id not in {s.id for s in wb_service.workbook_meta(row).sheets}:
        raise DomainError("not_found")
    _need_cond_formats(st)
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    return ok(
        request,
        await cond_format_service.apply_conditional_format(
            db, st.services, st.copies, row, entry, sheet_id, body
        ),
    )


@router.get(
    "/workbooks/{id}/sheets/{sheet_id}/conditional-look", response_model=Envelope[ConditionalLook]
)
async def conditional_look(
    id: str,
    sheet_id: str,
    request: Request,
    ctx: Ctx,
    db: Db,
    r0: Annotated[int, Query(ge=0)],
    c0: Annotated[int, Query(ge=0)],
    rows: Annotated[int, Query(ge=1, le=1000)],
    cols: Annotated[int, Query(ge=1, le=100)],
) -> Envelope[ConditionalLook]:
    """The colours the rules give to the cells of a window (only cells that get one are listed)."""
    st = request.app.state
    row = await get_owned(db, WorkbookRow, ctx.user.id, id)
    if sheet_id not in {s.id for s in wb_service.workbook_meta(row).sheets}:
        raise DomainError("not_found")
    _need_cond_formats(st)
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    look = await st.copies.call(
        entry,
        st.services.engine.conditional_look,
        entry.handle,
        entry.to_engine(sheet_id),
        r0,
        c0,
        rows,
        cols,
    )
    return ok(request, look.model_copy(update={"sheet_id": sheet_id}))


@router.get(
    "/workbooks/{id}/sheets/{sheet_id}/validations", response_model=Envelope[ValidationList]
)
async def list_validations(
    id: str, sheet_id: str, request: Request, ctx: Ctx, db: Db
) -> Envelope[ValidationList]:
    """The data-validation rules (drop-down lists) of a sheet."""
    st = request.app.state
    row = await get_owned(db, WorkbookRow, ctx.user.id, id)
    if sheet_id not in {s.id for s in wb_service.workbook_meta(row).sheets}:
        raise DomainError("not_found")
    _need_validation(st)
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    found = await st.copies.call(
        entry, st.services.engine.get_validations, entry.handle, entry.to_engine(sheet_id)
    )
    fixed = [
        v.model_copy(
            update={"ranges": [r.model_copy(update={"sheet_id": sheet_id}) for r in v.ranges]}
        )
        for v in found
    ]
    return ok(request, ValidationList(sheet_id=sheet_id, validations=fixed))


@router.put(
    "/workbooks/{id}/sheets/{sheet_id}/validations", response_model=Envelope[CellsChangedResult]
)
async def set_validation(
    id: str, sheet_id: str, body: SetValidationRequest, request: Request, ctx: Ctx, db: Db
) -> Envelope[CellsChangedResult]:
    """Make a range a drop-down list (or remove the rule there): one undoable history entry."""
    st = request.app.state
    row = await history_service.lock_workbook(db, ctx.user.id, id)
    if sheet_id not in {s.id for s in wb_service.workbook_meta(row).sheets}:
        raise DomainError("not_found")
    _need_validation(st)
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    return ok(
        request,
        await validation_service.apply_validation(
            db, st.services, st.copies, row, entry, sheet_id, body
        ),
    )


@router.get("/workbooks/{id}/sheets/{sheet_id}/audit", response_model=Envelope[AuditResult])
async def audit_sheet(
    id: str, sheet_id: str, request: Request, ctx: Ctx, db: Db
) -> Envelope[AuditResult]:
    """Silent mistakes in a sheet's formulas (rule based, read only)."""
    st = request.app.state
    row = await get_owned(db, WorkbookRow, ctx.user.id, id)
    if sheet_id not in {s.id for s in wb_service.workbook_meta(row).sheets}:
        raise DomainError("not_found")
    engine = st.services.engine
    if not isinstance(engine, FormulaAuditor):
        raise DomainError("bad_request", "Checking formulas needs the real engine.")
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    res: AuditResult = await st.copies.call(
        entry, engine.audit_sheet, entry.handle, entry.to_engine(sheet_id)
    )
    res.sheet_id = sheet_id
    for issue in res.issues:
        issue.sheet_id = sheet_id
    return ok(request, res)


@router.get(
    "/workbooks/{id}/sheets/{sheet_id}/cells/{r}/{c}/explain",
    response_model=Envelope[CellExplanation],
)
async def explain_cell(
    id: str,
    sheet_id: str,
    r: Annotated[int, Path(ge=0, le=1_048_575)],
    c: Annotated[int, Path(ge=0, le=16_383)],
    request: Request,
    ctx: Ctx,
    db: Db,
) -> Envelope[CellExplanation]:
    """What a cell holds and, for an error, the likely reasons (rule based, read only)."""
    st = request.app.state
    row = await get_owned(db, WorkbookRow, ctx.user.id, id)
    if sheet_id not in {s.id for s in wb_service.workbook_meta(row).sheets}:
        raise DomainError("not_found")
    engine = st.services.engine
    if not isinstance(engine, FormulaExplainer):
        raise DomainError("bad_request", "Explaining a cell needs the real engine.")
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    ex: CellExplanation = await st.copies.call(
        entry, engine.explain_cell, entry.handle, entry.to_engine(sheet_id), r, c
    )
    # sheet ids inside the answer are the engine's; the screen knows the public ones
    ex.sheet_id = sheet_id
    for ref in ex.references:
        if ref.sheet_id is not None:
            ref.sheet_id = entry.to_public(ref.sheet_id)
    for cause in ex.causes:
        if cause.sheet_id is not None:
            cause.sheet_id = entry.to_public(cause.sheet_id)
    return ok(request, ex)


def _need_merges(st: Any) -> None:
    if not isinstance(st.services.engine, MergeEngine):
        raise DomainError(
            "bad_request",
            "This engine version does not support merged cells.",
            details=[ErrorDetail(code="engine.not_implemented", message="merges")],
        )


@router.get("/workbooks/{id}/sheets/{sheet_id}/merges", response_model=Envelope[MergeList])
async def list_merges(
    id: str,
    sheet_id: str,
    request: Request,
    ctx: Ctx,
    db: Db,
    limit: Annotated[int, Query(ge=1, le=10_000)] = 2000,
) -> Envelope[MergeList]:
    """The merged ranges of a sheet: `total` is how many there are, `ranges` the first `limit`."""
    st = request.app.state
    row = await get_owned(db, WorkbookRow, ctx.user.id, id)
    if sheet_id not in {s.id for s in wb_service.workbook_meta(row).sheets}:
        raise DomainError("not_found")
    _need_merges(st)
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    found = await st.copies.call(
        entry, st.services.engine.get_merges, entry.handle, entry.to_engine(sheet_id)
    )
    public = [m.model_copy(update={"sheet_id": sheet_id}) for m in found[:limit]]
    return ok(request, MergeList(total=len(found), ranges=public))


def _public_objects(found: SheetObjects, pub: Callable[[str], str], sheet_id: str) -> SheetObjects:
    """The engine's sheet ids in the objects, replaced by the ids the app uses."""

    def rng(x: Range) -> Range:
        return x.model_copy(update={"sheet_id": pub(x.sheet_id)})

    def src(x: ExcelChartSource | None) -> ExcelChartSource | None:
        return x.model_copy(update={"range": rng(x.range)}) if x else None

    charts = [
        c.model_copy(update={"sheet_id": pub(c.sheet_id), "source": src(c.source)})
        for c in found.charts
    ]
    pivots = [
        p.model_copy(update={"sheet_id": pub(p.sheet_id), "location": rng(p.location)})
        for p in found.pivots
    ]
    return SheetObjects(sheet_id=sheet_id, charts=charts, pivots=pivots)


@router.get("/workbooks/{id}/file-extras", response_model=Envelope[FileExtras])
async def file_extras(id: str, request: Request, ctx: Ctx, db: Db) -> Envelope[FileExtras]:
    """The comments and external links the opened file carries (read only)."""
    st = request.app.state
    row = await get_owned(db, WorkbookRow, ctx.user.id, id)
    if not isinstance(st.services.engine, FileExtrasEngine):
        return ok(request, FileExtras())
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    found = await st.copies.call(entry, st.services.engine.get_file_extras, entry.handle)
    fixed = [c.model_copy(update={"sheet_id": entry.to_public(c.sheet_id)}) for c in found.comments]
    return ok(request, found.model_copy(update={"comments": fixed}))


@router.get("/workbooks/{id}/sheets/{sheet_id}/objects", response_model=Envelope[SheetObjects])
async def sheet_objects(
    id: str,
    sheet_id: str,
    request: Request,
    ctx: Ctx,
    db: Db,
) -> Envelope[SheetObjects]:
    """The charts and pivot tables the opened file has on a sheet (values read now). Read-only."""
    st = request.app.state
    row = await get_owned(db, WorkbookRow, ctx.user.id, id)
    if sheet_id not in {s.id for s in wb_service.workbook_meta(row).sheets}:
        raise DomainError("not_found")
    if not isinstance(st.services.engine, SheetObjectEngine):
        return ok(request, SheetObjects(sheet_id=sheet_id))
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    found = await st.copies.call(
        entry, st.services.engine.get_sheet_objects, entry.handle, entry.to_engine(sheet_id)
    )
    return ok(request, _public_objects(found, entry.to_public, sheet_id))


@router.post("/workbooks/{id}/sheets/{sheet_id}/merge", response_model=Envelope[CellsChangedResult])
async def merge_cells(
    id: str,
    sheet_id: str,
    body: MergeRequest,
    request: Request,
    ctx: Ctx,
    db: Db,
) -> Envelope[CellsChangedResult]:
    """Merge a range into one cell, keeping the top-left value (one entry)."""
    st = request.app.state
    row = await history_service.lock_workbook(db, ctx.user.id, id)
    if sheet_id not in {s.id for s in wb_service.workbook_meta(row).sheets}:
        raise DomainError("not_found")
    if not isinstance(st.services.engine, MergeMakerEngine):
        raise DomainError(
            "bad_request",
            "This engine version cannot merge cells.",
            details=[ErrorDetail(code="engine.not_implemented", message="merge")],
        )
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    result = await history_service.apply_merge(
        db, st.services, st.copies, row, entry, sheet_id, body
    )
    return ok(request, result)


@router.post(
    "/workbooks/{id}/sheets/{sheet_id}/unmerge", response_model=Envelope[CellsChangedResult]
)
async def unmerge_cells(
    id: str,
    sheet_id: str,
    body: UnmergeRequest,
    request: Request,
    ctx: Ctx,
    db: Db,
) -> Envelope[CellsChangedResult]:
    """Remove merged ranges, copying each top-left value into the cells it covered (one entry)."""
    st = request.app.state
    row = await history_service.lock_workbook(db, ctx.user.id, id)
    if sheet_id not in {s.id for s in wb_service.workbook_meta(row).sheets}:
        raise DomainError("not_found")
    _need_merges(st)
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    result = await history_service.apply_unmerge(
        db, st.services, st.copies, row, entry, sheet_id, body
    )
    return ok(request, result)


@router.post("/workbooks/{id}/sheets/{sheet_id}/fill", response_model=Envelope[CellsChangedResult])
async def fill_range(
    id: str,
    sheet_id: str,
    body: FillRequest,
    request: Request,
    ctx: Ctx,
    db: Db,
) -> Envelope[CellsChangedResult]:
    """Continue a range into the cells next to it (fill handle, Ctrl+D/R): one history entry."""
    st = request.app.state
    row = await history_service.lock_workbook(db, ctx.user.id, id)
    if sheet_id not in {s.id for s in wb_service.workbook_meta(row).sheets}:
        raise DomainError("not_found")
    _need_find_fill(st)
    if body.source.sheet_id != sheet_id or body.target.sheet_id != sheet_id:
        raise DomainError("validation_failed", "The fill ranges must be on this sheet.")
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    s, t = body.source, body.target
    edits = await st.copies.call(
        entry,
        st.services.engine.fill_edits,
        entry.handle,
        entry.to_engine(sheet_id),
        (s.r0, s.c0, s.r1, s.c1),
        (t.r0, t.c0, t.r1, t.c1),
    )
    result = await history_service.apply_edits(
        db,
        st.services,
        st.copies,
        row,
        entry,
        sheet_id,
        CellEditRequest(base_seq=body.base_seq, edits=edits),
    )
    return ok(request, result)


def _need_formatting(st: Any) -> None:
    if not st.services.formatting_available:
        raise DomainError(
            "operation_conflict",
            "This engine version does not support cell formatting.",
            details=[ErrorDetail(code="engine.not_implemented", message="format_cells")],
        )


@router.get("/workbooks/{id}/styles", response_model=Envelope[list[StyleInfo]])
async def get_styles(
    id: str,
    request: Request,
    ctx: Ctx,
    db: Db,
    ids: Annotated[str, Query(max_length=2000, description="comma separated format ids (Cell.s)")],
) -> Envelope[list[StyleInfo]]:
    """The look (font, colours, number format ...) behind the format ids that cells carry."""
    st = request.app.state
    row = await get_owned(db, WorkbookRow, ctx.user.id, id)
    _need_formatting(st)
    try:
        wanted = sorted({int(x) for x in ids.split(",") if x.strip()})[:500]
    except ValueError:
        raise DomainError("validation_failed", "ids must be whole numbers.") from None
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    found = await st.copies.call(entry, st.services.engine.get_styles, entry.handle, wanted)
    return ok(request, found)


@router.post(
    "/workbooks/{id}/sheets/{sheet_id}/format", response_model=Envelope[CellsChangedResult]
)
async def format_range(
    id: str, sheet_id: str, body: FormatRequest, request: Request, ctx: Ctx, db: Db
) -> Envelope[CellsChangedResult]:
    """Bold, fonts, colours, alignment, number format for a range: one history entry."""
    st = request.app.state
    row = await history_service.lock_workbook(db, ctx.user.id, id)
    if sheet_id not in {s.id for s in wb_service.workbook_meta(row).sheets}:
        raise DomainError("not_found")
    _need_formatting(st)
    if body.range.sheet_id != sheet_id:
        raise DomainError("validation_failed", "The range must be on this sheet.")
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    result = await history_service.apply_format(
        db, st.services, st.copies, row, entry, sheet_id, body
    )
    return ok(request, result)


@router.post(
    "/workbooks/{id}/sheets/{sheet_id}/paste-format", response_model=Envelope[CellsChangedResult]
)
async def paste_format(
    id: str, sheet_id: str, body: PasteFormatRequest, request: Request, ctx: Ctx, db: Db
) -> Envelope[CellsChangedResult]:
    """Paste only the look (fonts, colours, borders, number format) of one range onto another."""
    st = request.app.state
    row = await history_service.lock_workbook(db, ctx.user.id, id)
    if sheet_id not in {s.id for s in wb_service.workbook_meta(row).sheets}:
        raise DomainError("not_found")
    _need_formatting(st)
    known = {s.id for s in wb_service.workbook_meta(row).sheets}
    if body.target.sheet_id != sheet_id or body.source.sheet_id not in known:
        raise DomainError("validation_failed", "The target must be on this sheet.")
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    result = await history_service.apply_paste_format(
        db, st.services, st.copies, row, entry, sheet_id, body
    )
    return ok(request, result)


def _need_structure(st: Any) -> None:
    if not st.services.structure_available:
        raise DomainError(
            "operation_conflict",
            "This engine version cannot insert or delete rows and columns.",
            details=[ErrorDetail(code="engine.not_implemented", message="structure")],
        )


@router.post(
    "/workbooks/{id}/sheets/{sheet_id}/structure", response_model=Envelope[CellsChangedResult]
)
async def change_structure(
    id: str,
    sheet_id: str,
    body: StructureRequest,
    request: Request,
    ctx: Ctx,
    db: Db,
) -> Envelope[CellsChangedResult]:
    """Insert or delete rows / columns: formulas follow, one history entry (undoable). Sheets with
    merged cells, rules, comments, drawings, tables, charts and pivot tables move too; only a filter that is on,
    a cut through an array formula, data tables or overflow are refused (409)."""
    st = request.app.state
    row = await history_service.lock_workbook(db, ctx.user.id, id)
    if sheet_id not in {s.id for s in wb_service.workbook_meta(row).sheets}:
        raise DomainError("not_found")
    _need_structure(st)
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    result = await history_service.apply_structure(
        db, st.services, st.copies, row, entry, sheet_id, body
    )
    return ok(request, result)


@router.post("/workbooks/{id}/sheet-ops", response_model=Envelope[CellsChangedResult])
async def change_sheets(
    id: str, body: SheetOpRequest, request: Request, ctx: Ctx, db: Db
) -> Envelope[CellsChangedResult]:
    """Add, rename, show/hide, move or delete a sheet: formulas follow, one history entry
    (undoable). Workbooks whose names, charts, pivot tables or rules point at the sheet by name
    are refused (409) with the reason."""
    st = request.app.state
    row = await history_service.lock_workbook(db, ctx.user.id, id)
    _need_structure(st)
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    result = await history_service.apply_sheet_op(db, st.services, st.copies, row, entry, body)
    return ok(request, result)


@router.put("/workbooks/{id}/sheets/{sheet_id}/frozen", response_model=Envelope[SheetMeta])
async def set_frozen(
    id: str, sheet_id: str, body: FrozenRequest, request: Request, ctx: Ctx, db: Db
) -> Envelope[SheetMeta]:
    """Freeze the first rows and columns of a sheet (0/0 unfreezes). A view setting: it is kept
    with the workbook, is not part of the undo history and does not change any cell."""
    row = await history_service.lock_workbook(db, ctx.user.id, id)
    meta = dict(row.meta_json)
    sheets = [dict(s) for s in meta.get("sheets", [])]
    target = next((s for s in sheets if s["id"] == sheet_id), None)
    if target is None:
        raise DomainError("not_found")
    target["frozen"] = {"rows": body.rows, "cols": body.cols} if body.rows or body.cols else None
    meta["sheets"] = sheets
    row.meta_json = meta  # reassign: SQLAlchemy does not see in-place JSON mutation
    await db.commit()
    sheet = next(s for s in wb_service.workbook_meta(row).sheets if s.id == sheet_id)
    return ok(request, sheet)


def _need_calendar(st: Any) -> None:
    if not st.services.calendar_available:
        raise DomainError(
            "operation_conflict",
            "This engine version does not support calendars.",
            details=[ErrorDetail(code="engine.not_implemented", message="set_calendar")],
        )


@router.get("/workbooks/{id}/sheets/{sheet_id}/date-columns", response_model=Envelope[DateColumns])
async def get_date_columns(
    id: str, sheet_id: str, request: Request, ctx: Ctx, db: Db
) -> Envelope[DateColumns]:
    """Columns that hold dates, so the client can offer the Jalali/Gregorian/Hijri switch."""
    st = request.app.state
    _need_calendar(st)
    row = await get_owned(db, WorkbookRow, ctx.user.id, id)
    if sheet_id not in {s.id for s in wb_service.workbook_meta(row).sheets}:
        raise DomainError("not_found")
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    found = await st.copies.call(
        entry, st.services.engine.detect_date_columns, entry.handle, entry.to_engine(sheet_id)
    )
    return ok(
        request,
        DateColumns(sheet_id=sheet_id, columns=[DateColumn.model_validate(d) for d in found]),
    )


@router.put("/workbooks/{id}/calendar", response_model=Envelope[Workbook])
async def set_calendar(
    id: str, body: SetCalendarRequest, request: Request, ctx: Ctx, db: Db
) -> Envelope[Workbook]:
    """A view option, not an edit: no history entry. Dates are stored as serials either way; only
    how date functions read and write them changes, so the client reloads its cells afterwards."""
    st = request.app.state
    _need_calendar(st)
    row = await history_service.lock_workbook(db, ctx.user.id, id)
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    await st.copies.call(entry, st.services.engine.set_calendar, entry.handle, body.calendar)
    meta = dict(row.meta_json)
    meta["calendar"] = body.calendar
    row.meta_json = meta  # reassign: SQLAlchemy does not see in-place JSON mutation
    await history_service.commit_or_drop(db, st.copies, row.id)
    return ok(request, wb_service.workbook_meta(row))


class FilterBody(BaseModel):
    """The header filter of a sheet (null clears it): see the engine's `set_autofilter`."""

    filter: dict[str, Any] | None = None


def _need_filter(st: Any) -> None:
    if not st.services.filter_available:
        raise DomainError(
            "operation_conflict",
            "This engine version does not support filters.",
            details=[ErrorDetail(code="engine.not_implemented", message="set_autofilter")],
        )


async def _filter_entry(
    db: Any, st: Any, ctx: Any, id: str, sheet_id: str, *, lock: bool = False
) -> tuple[Any, Any]:
    if lock:
        row = await history_service.lock_workbook(db, ctx.user.id, id)
    else:
        row = await get_owned(db, WorkbookRow, ctx.user.id, id)
    _need_filter(st)  # after the ownership check: another user's workbook is a 404 either way
    if sheet_id not in {s.id for s in wb_service.workbook_meta(row).sheets}:
        raise DomainError("not_found")
    entry = await wb_service.ensure_open(
        db, st.services, st.copies, st.layout, row, time_limit=st.settings.import_timeout_seconds
    )
    return row, entry


@router.get("/workbooks/{id}/sheets/{sheet_id}/filter")
async def get_filter(
    id: str, sheet_id: str, request: Request, ctx: Ctx, db: Db
) -> Envelope[dict[str, Any]]:
    """The sheet's header filter and the row runs it hides ({filter: null, hidden: []} if none)."""
    st = request.app.state
    _row, entry = await _filter_entry(db, st, ctx, id, sheet_id)
    out = await st.copies.call(
        entry, st.services.engine.get_autofilter, entry.handle, entry.to_engine(sheet_id)
    )
    return ok(request, out)


@router.put("/workbooks/{id}/sheets/{sheet_id}/filter")
async def put_filter(
    id: str, sheet_id: str, body: FilterBody, request: Request, ctx: Ctx, db: Db
) -> Envelope[dict[str, Any]]:
    """Sets or clears the filter: a view option, not an edit (no history entry)."""
    st = request.app.state
    row, entry = await _filter_entry(db, st, ctx, id, sheet_id, lock=True)
    out = await st.copies.call(
        entry,
        st.services.engine.set_autofilter,
        entry.handle,
        entry.to_engine(sheet_id),
        body.filter,
    )
    meta = dict(row.meta_json)
    filters = dict(meta.get("filters") or {})
    spec = out["filter"]
    filters[sheet_id] = (
        None if spec is None or spec.get("locked") else spec
    )  # a locked one comes from the file
    meta["filters"] = filters
    row.meta_json = meta  # reassign: SQLAlchemy does not see in-place JSON mutation
    await history_service.commit_or_drop(db, st.copies, row.id)
    return ok(request, out)


@router.get("/workbooks/{id}/sheets/{sheet_id}/filter/values")
async def get_filter_values(
    id: str,
    sheet_id: str,
    request: Request,
    ctx: Ctx,
    db: Db,
    col: Annotated[int, Query(ge=0)],
    q: Annotated[str, Query(max_length=200)] = "",
    limit: Annotated[int, Query(ge=1, le=1000)] = 500,
) -> Envelope[dict[str, Any]]:
    """The distinct values of a filtered column for its menu (rows that pass the other columns)."""
    st = request.app.state
    _row, entry = await _filter_entry(db, st, ctx, id, sheet_id)
    out = await st.copies.call(
        entry,
        st.services.engine.filter_values,
        entry.handle,
        entry.to_engine(sheet_id),
        col,
        q,
        limit,
    )
    return ok(request, out)


@router.get("/workbooks/{id}/sheets/{sheet_id}/current-region")
async def get_current_region(
    id: str,
    sheet_id: str,
    request: Request,
    ctx: Ctx,
    db: Db,
    r: Annotated[int, Query(ge=0)],
    c: Annotated[int, Query(ge=0)],
) -> Envelope[dict[str, Any]]:
    """The block of filled cells around (r, c): the range a new filter covers."""
    st = request.app.state
    _row, entry = await _filter_entry(db, st, ctx, id, sheet_id)
    out = await st.copies.call(
        entry, st.services.engine.current_region, entry.handle, entry.to_engine(sheet_id), r, c
    )
    return ok(request, out)


@router.post("/workbooks/{id}/save", response_model=Envelope[FileRecord])
async def save_workbook(id: str, request: Request, ctx: Ctx, db: Db) -> Envelope[FileRecord]:
    """Writes the working copy as a new xlsx version (the previous one stays; history up to now is
    baked into it). The workbook reopens from the newest version."""
    rec = await exports_service.save_version(db, request.app.state, ctx.user.id, id)
    return ok(request, file_out(rec))


@router.post("/workbooks/{id}/export", status_code=202, response_model=Envelope[Job])
async def export_workbook(
    id: str, body: ExportRequest, request: Request, ctx: Ctx, db: Db
) -> Envelope[Job]:
    """Always a job: poll GET /jobs/{id}; the result is a file (GET /files/{id}/download) and the
    export report is at GET /jobs/{id}/compatibility."""
    st = request.app.state
    row = await get_owned(db, WorkbookRow, ctx.user.id, id)
    sheet_ids = {s.id for s in wb_service.workbook_meta(row).sheets}
    if body.format == "csv" and body.sheet_id not in sheet_ids:
        raise DomainError("validation_failed", "A csv export needs a valid sheet_id.")
    job_id = await st.runner.submit(
        db, ctx.user.id, "export", {"doc_id": id, "request": body.model_dump(mode="json")}
    )
    await db.commit()
    job = await db.get(JobRow, job_id)
    if job is None:
        raise DomainError("internal_error")
    return ok(request, job_out(job))
