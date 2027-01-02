"""Read-only share links: made by the owner, opened by anyone who has the secret.

The secret is 256 random bits; only its SHA-256 is stored. A link that is unknown, revoked or
expired answers exactly like one that never existed (404), so nothing is learnt by trying.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from gridora_contracts.models import ShareCreated, ShareLink
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..core.errors import DomainError
from ..db.models import ShareLinkRow, User, WorkbookRow

MAX_LINKS_PER_WORKBOOK = 20


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def link_out(row: ShareLinkRow) -> ShareLink:
    return ShareLink(id=str(row.id), created_at=row.created_at, expires_at=row.expires_at)


async def create_link(
    db: AsyncSession, wb: WorkbookRow, expires_in_days: int | None
) -> ShareCreated:
    live = (
        (
            await db.execute(
                select(ShareLinkRow).where(
                    ShareLinkRow.document_id == wb.id,
                    ShareLinkRow.revoked_at.is_(None),
                    # an expired link is dead and is not listed: it must not use up the limit
                    ShareLinkRow.expires_at.is_(None)
                    | (ShareLinkRow.expires_at > datetime.now(UTC)),
                )
            )
        )
        .scalars()
        .all()
    )
    if len(live) >= MAX_LINKS_PER_WORKBOOK:
        raise DomainError(
            "validation_failed", "This workbook already has the most share links allowed."
        )
    token = secrets.token_urlsafe(32)
    expires = datetime.now(UTC) + timedelta(days=expires_in_days) if expires_in_days else None
    row = ShareLinkRow(
        document_id=wb.id, owner_id=wb.owner_id, token_hash=hash_token(token), expires_at=expires
    )
    db.add(row)
    await db.flush()
    await db.refresh(row)
    base = link_out(row)
    return ShareCreated(**base.model_dump(), token=token, path=f"/s/{token}")


async def list_links(db: AsyncSession, wb: WorkbookRow) -> list[ShareLink]:
    rows = (
        (
            await db.execute(
                select(ShareLinkRow)
                .where(
                    ShareLinkRow.document_id == wb.id,
                    ShareLinkRow.revoked_at.is_(None),
                    ShareLinkRow.expires_at.is_(None)
                    | (ShareLinkRow.expires_at > datetime.now(UTC)),
                )
                .order_by(ShareLinkRow.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    return [link_out(r) for r in rows]


async def revoke_link(db: AsyncSession, wb: WorkbookRow, raw_id: str) -> None:
    try:
        link_id = uuid.UUID(raw_id)
    except ValueError:
        raise DomainError("not_found") from None
    row = (
        await db.execute(
            select(ShareLinkRow).where(
                ShareLinkRow.id == link_id,
                ShareLinkRow.document_id == wb.id,
                ShareLinkRow.revoked_at.is_(None),
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise DomainError("not_found")
    row.revoked_at = datetime.now(UTC)


async def resolve(db: AsyncSession, token: str) -> WorkbookRow:
    """The workbook a live link opens; 404 for anything else."""
    if not token or len(token) > 100:
        raise DomainError("not_found")
    now = datetime.now(UTC)
    link = (
        await db.execute(
            select(ShareLinkRow).where(
                ShareLinkRow.token_hash == hash_token(token), ShareLinkRow.revoked_at.is_(None)
            )
        )
    ).scalar_one_or_none()
    if link is None or (link.expires_at is not None and link.expires_at <= now):
        raise DomainError("not_found")
    wb = await db.get(WorkbookRow, link.document_id)
    if wb is None:
        raise DomainError("not_found")
    owner = await db.get(User, wb.owner_id)
    if owner is None or not owner.is_active:  # a disabled account shares nothing
        raise DomainError("not_found")
    return wb
