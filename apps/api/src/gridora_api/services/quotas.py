"""What one account may keep on this server (admins are exempt). Checked before the work is done."""

from __future__ import annotations

import uuid

from gridora_contracts.models import ErrorDetail
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from ..config import Settings
from ..core.errors import DomainError
from ..db.models import StoredFile, User, Workspace
from ..storage.layout import StorageLayout


def _over(code: str, message: str) -> DomainError:
    return DomainError(
        "operation_conflict", message, details=[ErrorDetail(code=code, message=code)]
    )


async def _one_at_a_time(db: AsyncSession, user_id: uuid.UUID) -> None:
    """Held until commit: two uploads at once cannot both see the same free space."""
    await db.execute(select(User.id).where(User.id == user_id).with_for_update(key_share=True))


async def check_workspace_slot(db: AsyncSession, settings: Settings, user: User) -> None:
    if user.role == "admin":
        return
    await _one_at_a_time(db, user.id)
    n = (
        await db.execute(
            select(func.count()).select_from(Workspace).where(Workspace.owner_id == user.id)
        )
    ).scalar_one()
    if n >= settings.max_workspaces_per_user:
        raise _over("quota.workspaces", "You have reached the number of workspaces allowed.")


def table_bytes(settings: Settings, owner_id: uuid.UUID) -> int:
    """Blocking. Data Tables are Parquet files on disk (every kept version), not `files` rows."""
    layout = StorageLayout(settings.data_root)
    folder = layout.table_path(str(owner_id), str(owner_id), 1).parent.parent  # .../tables
    total = 0
    for path in folder.rglob("*"):
        try:
            if path.is_file():
                total += path.stat().st_size
        except OSError:  # removed while we were looking
            continue
    return total


async def storage_used(db: AsyncSession, settings: Settings, owner_id: uuid.UUID) -> int:
    total = (
        await db.execute(
            select(func.coalesce(func.sum(StoredFile.size_bytes), 0)).where(
                StoredFile.owner_id == owner_id
            )
        )
    ).scalar_one()
    return int(total) + await run_in_threadpool(table_bytes, settings, owner_id)


async def check_storage(db: AsyncSession, settings: Settings, user: User, incoming: int) -> None:
    if user.role == "admin":
        return
    await _one_at_a_time(db, user.id)
    if await storage_used(db, settings, user.id) + incoming > settings.user_storage_bytes:
        raise _over("quota.storage", "Your storage space is full; delete files to upload more.")
