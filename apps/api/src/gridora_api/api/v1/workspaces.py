from __future__ import annotations

import re
import uuid
from typing import Annotated, Literal, cast

from fastapi import APIRouter, Depends, Request
from fastapi.responses import FileResponse
from gridora_contracts.models import FileRecord
from gridora_contracts.models import Workspace as WorkspaceOut
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ...core.envelope import Envelope, ok
from ...core.errors import DomainError, request_id_of
from ...db.models import DataTableRow, Document, StoredFile, WorkbookRow, Workspace
from ...db.repos.owned import get_owned, list_owned
from ...db.session import get_db
from ...services import audit, blank, quotas
from ...services import files as file_service
from ...services import tables as table_service
from ...services.auth import AuthContext
from ...services.uploads import StoredUpload, clean_display_name, extension_of
from ..deps import auth, client_ip

router = APIRouter(tags=["workspaces"])
Ctx = Annotated[AuthContext, Depends(auth)]
Db = Annotated[AsyncSession, Depends(get_db)]
_CTRL = re.compile(r"[\x00-\x1f\x7f]")


class NameBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)

    @field_validator("name")
    @classmethod
    def _clean(cls, v: str) -> str:
        v = v.strip()
        if not v or _CTRL.search(v):
            raise ValueError("name must be non-empty text without control characters")
        return v


class UploadResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    file: FileRecord
    job_id: str


def ws_out(w: Workspace) -> WorkspaceOut:
    return WorkspaceOut(
        id=str(w.id), owner_id=str(w.owner_id), name=w.name, created_at=w.created_at
    )


def file_out(f: StoredFile) -> FileRecord:
    # Built field by field: storage_key is never part of the response model.
    return FileRecord(
        id=str(f.id),
        workspace_id=str(f.workspace_id),
        owner_id=str(f.owner_id),
        kind=cast(Literal["workbook", "table", "original", "export"], f.kind),
        display_name=f.display_name,
        size_bytes=f.size_bytes,
        sha256=f.sha256,
        created_at=f.created_at,
        parent_id=str(f.parent_id) if f.parent_id else None,
    )


@router.get("/workspaces", response_model=Envelope[list[WorkspaceOut]])
async def list_workspaces(request: Request, ctx: Ctx, db: Db) -> Envelope[list[WorkspaceOut]]:
    rows = await list_owned(db, Workspace, ctx.user.id)
    return ok(request, [ws_out(w) for w in rows])


@router.post("/workspaces", status_code=201, response_model=Envelope[WorkspaceOut])
async def create_workspace(
    body: NameBody, request: Request, ctx: Ctx, db: Db
) -> Envelope[WorkspaceOut]:
    await quotas.check_workspace_slot(db, request.app.state.settings, ctx.user)
    w = Workspace(owner_id=ctx.user.id, name=body.name)
    db.add(w)
    audit.record(
        db,
        action="workspace.create",
        outcome="success",
        actor_id=ctx.user.id,
        target_kind="workspace",
        target_id=str(w.id),
        ip=client_ip(request),
        request_id=request_id_of(request),
    )
    await db.commit()
    return ok(request, ws_out(w))


@router.get("/workspaces/{id}", response_model=Envelope[WorkspaceOut])
async def get_workspace(id: str, request: Request, ctx: Ctx, db: Db) -> Envelope[WorkspaceOut]:
    return ok(request, ws_out(await get_owned(db, Workspace, ctx.user.id, id)))


@router.patch("/workspaces/{id}", response_model=Envelope[WorkspaceOut])
async def rename_workspace(
    id: str, body: NameBody, request: Request, ctx: Ctx, db: Db
) -> Envelope[WorkspaceOut]:
    w = await get_owned(db, Workspace, ctx.user.id, id)
    w.name = body.name
    await db.commit()
    return ok(request, ws_out(w))


@router.delete("/workspaces/{id}", status_code=204)
async def delete_workspace(
    id: str, request: Request, ctx: Ctx, db: Db, confirm: bool = False
) -> None:
    w = await get_owned(db, Workspace, ctx.user.id, id)
    if not confirm:
        raise DomainError(
            "operation_conflict", "Deleting a workspace is destructive; resend with ?confirm=true."
        )
    files = await list_owned(
        db, StoredFile, ctx.user.id, StoredFile.workspace_id == w.id, limit=100_000
    )
    keys = [f.storage_key for f in files]
    doc_ids = (
        (await db.execute(select(WorkbookRow.id).where(WorkbookRow.workspace_id == w.id)))
        .scalars()
        .all()
    )
    table_ids = (
        (await db.execute(select(DataTableRow.id).where(DataTableRow.workspace_id == w.id)))
        .scalars()
        .all()
    )
    await db.execute(delete(Document).where(Document.id.in_([*doc_ids, *table_ids])))
    await db.execute(
        delete(Workspace).where(Workspace.id == w.id, Workspace.owner_id == ctx.user.id)
    )
    audit.record(
        db,
        action="workspace.delete",
        outcome="success",
        actor_id=ctx.user.id,
        target_kind="workspace",
        target_id=str(w.id),
        ip=client_ip(request),
        request_id=request_id_of(request),
    )
    await db.commit()
    for d in doc_ids:
        request.app.state.copies.drop(str(d))
    file_service.remove_stored(request.app.state.layout, keys)  # after commit; best effort
    table_service.remove_table_files(request.app.state.layout, ctx.user.id, list(table_ids))


@router.get("/workspaces/{id}/files", response_model=Envelope[list[FileRecord]])
async def list_files(id: str, request: Request, ctx: Ctx, db: Db) -> Envelope[list[FileRecord]]:
    w = await get_owned(db, Workspace, ctx.user.id, id)
    rows = await list_owned(
        db, StoredFile, ctx.user.id, StoredFile.workspace_id == w.id, limit=100_000
    )
    return ok(request, [file_out(f) for f in rows])


async def _lineage(db: AsyncSession, ctx: AuthContext, f: StoredFile) -> list[StoredFile]:
    """The file and every version saved from it (and what was derived): one card on Home."""
    same_workspace = StoredFile.workspace_id == f.workspace_id
    files = await list_owned(db, StoredFile, ctx.user.id, same_workspace, limit=100_000)
    by_id = {x.id: x for x in files}
    root = f
    for _ in range(100):
        if root.parent_id is None or root.parent_id not in by_id:
            break
        root = by_id[root.parent_id]

    def root_of(x: StoredFile) -> uuid.UUID:
        cur = x
        for _ in range(100):
            if cur.parent_id is None or cur.parent_id not in by_id:
                break
            cur = by_id[cur.parent_id]
        return cur.id

    return [x for x in files if root_of(x) == root.id]


@router.patch("/files/{id}", response_model=Envelope[FileRecord])
async def rename_file(
    id: str, body: NameBody, request: Request, ctx: Ctx, db: Db
) -> Envelope[FileRecord]:
    """Renames a file card: the upload and every version saved from it share the new name."""
    f = await get_owned(db, StoredFile, ctx.user.id, id)
    name = clean_display_name(body.name)
    ext = extension_of(f.display_name)
    if ext and not name.lower().endswith(f".{ext.lower()}"):
        name = f"{name}.{ext}"  # the format is the file's, not the name's
    group = await _lineage(db, ctx, f)
    for x in group:
        if x.kind in ("workbook", "original"):
            x.display_name = name
    ids = [x.id for x in group]
    for wb in (await db.execute(select(WorkbookRow).where(WorkbookRow.file_id.in_(ids)))).scalars():
        wb.name = name
        wb.meta_json = {**wb.meta_json, "name": name}  # the workbook's own copy of the name
    audit.record(
        db,
        action="file.rename",
        outcome="success",
        actor_id=ctx.user.id,
        target_kind="file",
        target_id=str(f.id),
        ip=client_ip(request),
        request_id=request_id_of(request),
    )
    await db.commit()
    return ok(request, file_out(f))


@router.delete("/files/{id}", status_code=204)
async def delete_file(id: str, request: Request, ctx: Ctx, db: Db, confirm: bool = False) -> None:
    """Deletes a file card for good: its versions, the open workbook, charts and tools of it."""
    f = await get_owned(db, StoredFile, ctx.user.id, id)
    if not confirm:
        raise DomainError(
            "operation_conflict", "Deleting a file is destructive; resend with ?confirm=true."
        )
    group = await _lineage(db, ctx, f)
    ids = [x.id for x in group]
    keys = [x.storage_key for x in group]
    doc_ids = (
        (await db.execute(select(WorkbookRow.id).where(WorkbookRow.file_id.in_(ids))))
        .scalars()
        .all()
    )
    await db.execute(delete(Document).where(Document.id.in_(list(doc_ids))))
    await db.execute(delete(StoredFile).where(StoredFile.id.in_(ids)))
    audit.record(
        db,
        action="file.delete",
        outcome="success",
        actor_id=ctx.user.id,
        target_kind="file",
        target_id=str(f.id),
        ip=client_ip(request),
        request_id=request_id_of(request),
    )
    await db.commit()
    for d in doc_ids:
        request.app.state.copies.drop(str(d))
    file_service.remove_stored(request.app.state.layout, keys)


async def _register_upload(
    request: Request, ctx: AuthContext, db: AsyncSession, w: Workspace, stored: StoredUpload
) -> UploadResult:
    """Quota, storage record, import job and audit entry for a file already in quarantine."""
    settings = request.app.state.settings
    rec: StoredFile | None = None
    try:
        await quotas.check_storage(db, settings, ctx.user, stored.size)
        rec = await file_service.finalize_upload(
            db, request.app.state.layout, owner_id=ctx.user.id, workspace_id=w.id, stored=stored
        )
        job_id = await request.app.state.runner.submit(
            db,
            ctx.user.id,
            "import",
            {"file_id": str(rec.id), "request_id": request_id_of(request)},
        )
        audit.record(
            db,
            action="file.upload",
            outcome="success",
            actor_id=ctx.user.id,
            target_kind="file",
            target_id=str(rec.id),
            ip=client_ip(request),
            request_id=request_id_of(request),
        )
        await db.commit()
    except BaseException:
        if rec is not None:  # the file was already moved into place; do not leave an orphan
            file_service.remove_stored(request.app.state.layout, [rec.storage_key])
        stored.quarantine.unlink(missing_ok=True)
        raise
    return UploadResult(file=file_out(rec), job_id=str(job_id))


@router.post("/workspaces/{id}/files", status_code=201, response_model=Envelope[UploadResult])
async def upload_file(id: str, request: Request, ctx: Ctx, db: Db) -> Envelope[UploadResult]:
    w = await get_owned(db, Workspace, ctx.user.id, id)  # ownership BEFORE reading the body
    settings = request.app.state.settings
    cl = request.headers.get("content-length")
    stored = await file_service.receive(
        request.stream(),
        request.headers.get("content-type", ""),
        int(cl) if cl and cl.isdigit() else None,
        request.app.state.layout,
        settings.max_upload_bytes,
    )
    return ok(request, await _register_upload(request, ctx, db, w, stored))


class NewFileBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=120)
    rtl: bool = True

    @field_validator("name")
    @classmethod
    def _clean(cls, v: str) -> str:
        v = v.strip()
        if not v or _CTRL.search(v):
            raise ValueError("name must be non-empty text without control characters")
        return v


@router.post("/workspaces/{id}/files/new", status_code=201, response_model=Envelope[UploadResult])
async def new_file(
    id: str, body: NewFileBody, request: Request, ctx: Ctx, db: Db
) -> Envelope[UploadResult]:
    """An empty workbook made here, not uploaded; imported like any file (a job to wait for)."""
    w = await get_owned(db, Workspace, ctx.user.id, id)
    stored = blank.store_blank(request.app.state.layout, body.name, rtl=body.rtl)
    return ok(request, await _register_upload(request, ctx, db, w, stored))


@router.get("/files/{id}/download")
async def download_file(id: str, request: Request, ctx: Ctx, db: Db) -> FileResponse:
    f = await get_owned(db, StoredFile, ctx.user.id, id)
    path = request.app.state.layout.resolve_key(f.storage_key)
    if not path.is_file():
        raise DomainError("not_found")
    return FileResponse(
        path,
        media_type="application/octet-stream",
        filename=f.display_name,
        content_disposition_type="attachment",
    )
