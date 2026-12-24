"""Watching a session while it runs, and telling the person in it something.

The gateway stores a recording piece by piece, encrypted, while the session runs. Watching
reads those pieces: no connection to the gateway is needed, so it works whichever node holds
the session. While someone watches, the gateway stores a piece every second.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import timedelta

from src.contracts.dto.sessions.gateway_session_dto import GatewaySessionDTO
from src.contracts.dto.sessions.live_session_dto import AttendedDTO, LivePartDTO
from src.core.context import Actor
from src.core.enums import KeyPurpose
from src.errors.exceptions import ConflictError, NotFoundError
from src.models.base import utcnow
from src.repositories.sessions.gateway_session_repository import GatewaySessionRepository
from src.repositories.sessions.live_session_repository import LiveSessionRepository
from src.services.audit.audit_service import AuditService
from src.services.keys.tenant_key_service import TenantKeyService
from src.services.session_recordings.recording_format import (
    ChunkOpener,
    RecordingIntegrityError,
    files_key_version_of,
)
from src.services.session_recordings.recording_objects import chunk_key, header_key
from src.storage.object_store import ObjectNotFound, ObjectStore

# Whoever has not asked for this long has stopped watching, and starts again on the record.
WATCH_LAPSES = timedelta(minutes=1)
_FAST_FOR = timedelta(seconds=15)
_AT_ONCE = 16  # pieces read at the same time
_PART_BYTES = 4_000_000


class LiveSessionService:
    def __init__(
        self,
        repo: LiveSessionRepository,
        sessions: GatewaySessionRepository,
        store: ObjectStore,
        keys: TenantKeyService,
        audit: AuditService,
    ) -> None:
        self._repo = repo
        self._sessions = sessions
        self._store = store
        self._tenant_keys = keys
        self._audit = audit

    async def _running(self, session_id: uuid.UUID) -> GatewaySessionDTO:
        row = await self._sessions.get(session_id)
        if row is None:
            raise NotFoundError("Session not found")
        if row.status != "active":
            raise ConflictError("The session has ended")
        return row

    async def _record(self, actor: Actor, action: str, row: GatewaySessionDTO, **more) -> None:
        await self._audit.record(
            actor,
            action,
            object_type="session",
            object_id=row.id,
            details={"user": row.username, "target": row.target_name, **more},
        )
        await self._repo.commit()

    # ── Watching ──

    async def watch(self, actor: Actor, session_id: uuid.UUID) -> None:
        row = await self._running(session_id)
        await self._repo.watch(row.id, actor.id)
        await self._record(actor, "session.watch", row)

    async def part(self, actor: Actor, session_id: uuid.UUID, start: int) -> LivePartDTO:
        """The recording from its piece ``start`` on. Only for who started watching."""
        now = utcnow()
        if not await self._repo.still_watching(session_id, actor.id, now, now - WATCH_LAPSES):
            raise ConflictError("Start watching first")
        await self._repo.commit()
        row = await self._sessions.get(session_id)
        if row.status != "active":
            return LivePartDTO(b"", start, ended=True)
        opener = await self._opener(session_id)
        if opener is None:
            return LivePartDTO(b"", start, ended=False)
        parts: list[bytes] = []
        index, size, more, wanted = start, 0, True, 1
        while more and size < _PART_BYTES:
            frames = await asyncio.gather(
                *(self._piece(session_id, index + i) for i in range(wanted))
            )
            wanted = _AT_ONCE  # only once there is something: most of the time there is not
            for frame in frames:
                if frame is None:
                    more = False
                    break
                parts.append(self._open(opener, index, frame))
                size += len(parts[-1])
                index += 1
        if not parts and await self._skipped(session_id, index):
            raise ConflictError(
                "A part of the picture did not reach storage. The replay will be complete."
            )
        return LivePartDTO(b"".join(parts), index, ended=False, more=more)

    async def _opener(self, session_id: uuid.UUID) -> ChunkOpener | None:
        try:
            header = await self._store.get(header_key(session_id))
        except ObjectNotFound:
            return None  # just starting, or just ending
        key = await self._tenant_keys.version(KeyPurpose.FILES, files_key_version_of(header))
        if key is None:
            raise ConflictError("The key of this recording is not available")
        return ChunkOpener(header, key, session_id)

    @staticmethod
    def _open(opener: ChunkOpener, index: int, frame: bytes) -> bytes:
        try:
            return opener.framed(index, frame)
        except RecordingIntegrityError as exc:
            raise ConflictError(f"The recording failed its integrity check: {exc}") from exc

    async def _piece(self, session_id: uuid.UUID, index: int) -> bytes | None:
        try:
            return await self._store.get(chunk_key(session_id, index))
        except ObjectNotFound:
            return None

    async def _skipped(self, session_id: uuid.UUID, index: int) -> bool:
        """Pieces are stored in order: one missing before another will not come any more."""
        return await self._store.exists(
            chunk_key(session_id, index + 1)
        ) and not await self._store.exists(chunk_key(session_id, index))

    # ── Messages ──

    async def tell(self, actor: Actor, session_id: uuid.UUID, text: str) -> None:
        row = await self._running(session_id)
        if row.mode == "exec":
            raise ConflictError("A single command runs in this session: nobody would see it")
        await self._repo.add_message(row.id, actor.id, text)
        await self._record(actor, "session.message", row, text=text)

    # ── For the gateway ──

    async def attend(self, session_ids: list[uuid.UUID]) -> AttendedDTO:
        now = utcnow()
        found = await self._repo.attend(session_ids, now, now - _FAST_FOR)
        await self._repo.commit()
        return found
