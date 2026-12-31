"""Rows that are only clutter once they are old. The audit log and stored files are kept."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..config import Settings
from ..db.models import AuthSession, JobRow

JOB_KEEP = timedelta(days=30)


async def purge(sessionmaker: async_sessionmaker[AsyncSession], settings: Settings) -> None:
    now = datetime.now(UTC)
    idle = timedelta(seconds=settings.session_idle_seconds)
    async with sessionmaker() as db:
        await db.execute(
            delete(AuthSession).where(
                (AuthSession.expires_at <= now) | (AuthSession.last_seen_at < now - idle)
            )
        )
        await db.execute(
            delete(JobRow).where(
                JobRow.status.in_(("succeeded", "failed")), JobRow.finished_at < now - JOB_KEEP
            )
        )
        await db.commit()
