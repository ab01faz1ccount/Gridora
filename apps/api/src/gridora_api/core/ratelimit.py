"""Login rate limiting backed by Postgres (no Redis). Keys are hashed; raw usernames never stored.

An attempt is counted with one atomic upsert before the password is checked.
"""

from __future__ import annotations

import hashlib
import math
from datetime import UTC, datetime, timedelta

from sqlalchemy import case, delete, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import LoginAttempt
from .errors import DomainError


def user_key(username: str) -> str:
    return "u:" + hashlib.sha256(username.lower().encode()).hexdigest()[:64]


def pair_key(username: str, ip: str | None) -> str:
    """One person at one address: 5 wrong passwords lock THAT pair, not the account for everyone."""
    raw = username.lower() + "\0" + (ip or "unknown")
    return "p:" + hashlib.sha256(raw.encode()).hexdigest()[:64]


def ip_key(ip: str | None) -> str:
    return "i:" + hashlib.sha256((ip or "unknown").encode()).hexdigest()[:64]


def register_key(ip: str | None) -> str:
    return "r:" + hashlib.sha256((ip or "unknown").encode()).hexdigest()[:64]


class LoginLimiter:
    def __init__(
        self, window_seconds: int, max_user: int, max_ip: int, max_register: int = 10
    ) -> None:
        self.window = timedelta(seconds=window_seconds)
        # "u" (all addresses together) is only a ceiling against a guessing attack spread over many
        # addresses; it is much looser than "p", so a stranger cannot lock the owner out.
        self.limits = {"p": max_user, "u": max_user * 10, "i": max_ip, "r": max_register}

    async def consume(self, db: AsyncSession, keys: list[str]) -> None:
        """Count this attempt BEFORE the slow work and commit. Attempts running at the same time
        see each other, so a burst cannot get more tries than the limit. A successful one gives
        its count back (refund); a refused one is not counted."""
        now = datetime.now(UTC)
        cutoff = now - self.window
        retry = 0
        for key in sorted(keys):  # one order for everyone: no deadlock between attempts
            insert = pg_insert(LoginAttempt).values(key=key, window_start=now, count=1)
            expired = LoginAttempt.window_start < cutoff
            stmt = insert.on_conflict_do_update(
                index_elements=[LoginAttempt.key],
                set_={
                    "count": case((expired, 1), else_=LoginAttempt.count + 1),
                    "window_start": case((expired, now), else_=LoginAttempt.window_start),
                },
            ).returning(LoginAttempt.count, LoginAttempt.window_start)
            count, start = (await db.execute(stmt)).one()
            if count > self.limits[key[0]]:
                retry = max(retry, 1, math.ceil((start + self.window - now).total_seconds()))
        if retry:
            await self.refund(db, keys)
            await db.commit()
            raise DomainError("rate_limited", headers={"Retry-After": str(retry)})
        # Keep the table small: forget windows that ended long ago.
        await db.execute(
            delete(LoginAttempt).where(LoginAttempt.window_start < now - 2 * self.window)
        )
        await db.commit()

    async def refund(self, db: AsyncSession, keys: list[str]) -> None:
        for key in sorted(keys):
            await db.execute(
                update(LoginAttempt)
                .where(LoginAttempt.key == key, LoginAttempt.count > 0)
                .values(count=LoginAttempt.count - 1)
            )

    async def reset(self, db: AsyncSession, key: str) -> None:
        await db.execute(delete(LoginAttempt).where(LoginAttempt.key == key))
