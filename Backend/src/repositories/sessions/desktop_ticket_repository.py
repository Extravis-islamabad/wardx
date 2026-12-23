"""One-use tickets that open a remote desktop (access.desktop_tickets)."""

from __future__ import annotations

import uuid

from sqlalchemy import text

from src.repositories.base import BaseRepository

# Taking a ticket deletes it, so of two attempts with the same one only the first succeeds.
_TAKE = """
DELETE FROM access.desktop_tickets WHERE token_hash = :h
RETURNING user_id, account_id, source_ip, expires_at > clock_timestamp() AS fresh
"""


class DesktopTicketRepository(BaseRepository):
    async def add(
        self,
        token_hash: str,
        *,
        user_id: uuid.UUID,
        account_id: uuid.UUID,
        source_ip: str | None,
        seconds: int,
    ) -> None:
        await self._session.execute(
            text("DELETE FROM access.desktop_tickets WHERE expires_at < clock_timestamp()")
        )
        await self._session.execute(
            text(
                "INSERT INTO access.desktop_tickets VALUES "
                "(:h, :u, :a, :ip, clock_timestamp() + make_interval(secs => :s))"
            ),
            {"h": token_hash, "u": user_id, "a": account_id, "ip": source_ip, "s": seconds},
        )

    async def take(self, token_hash: str) -> tuple[uuid.UUID, uuid.UUID, str | None] | None:
        """(user, account, address it was given to), or None if unknown, used or too old."""
        row = (await self._session.execute(text(_TAKE), {"h": token_hash})).one_or_none()
        return (row.user_id, row.account_id, row.source_ip) if row and row.fresh else None
