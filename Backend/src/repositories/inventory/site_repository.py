"""Sites and their engines (inventory.sites, inventory.site_engines)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import IntegrityError

from src.contracts.dto.inventory.site_dto import SiteDTO, SiteEngineDTO
from src.errors.exceptions import ConflictError
from src.models import DiscoverySource, Site, SiteEngine, Target
from src.repositories.base import BaseRepository


def _engine(row: SiteEngine, fresh_after: datetime) -> SiteEngineDTO:
    return SiteEngineDTO(
        id=row.id,
        site_id=row.site_id,
        name=row.name,
        public_key=row.public_key,
        fingerprint=row.fingerprint,
        online=bool(row.connected_at and row.last_seen_at and row.last_seen_at >= fresh_after),
        connected_at=row.connected_at,
        last_seen_at=row.last_seen_at,
        remote_address=row.remote_address,
    )


class SiteRepository(BaseRepository):
    async def sites(self, fresh_after: datetime, *conditions) -> list[SiteDTO]:
        targets = (
            select(func.count())
            .select_from(Target)
            .where(Target.site_id == Site.id)
            .scalar_subquery()
        )
        again = {"populate_existing": True}
        rows = (
            await self._session.execute(
                select(Site, targets).where(*conditions).order_by(func.lower(Site.name)),
                execution_options=again,
            )
        ).all()
        engines = await self._session.scalars(
            select(SiteEngine)
            .where(SiteEngine.site_id.in_([s.id for s, _ in rows]))
            .order_by(func.lower(SiteEngine.name)),
            execution_options=again,
        )
        by_site: dict[uuid.UUID, list[SiteEngineDTO]] = {}
        for e in engines:
            by_site.setdefault(e.site_id, []).append(_engine(e, fresh_after))
        return [
            SiteDTO(
                id=s.id,
                name=s.name,
                description=s.description,
                is_active=s.is_active,
                offline_since=s.offline_since,
                target_count=count,
                engines=by_site.get(s.id, []),
            )
            for s, count in rows
        ]

    async def site(self, site_id: uuid.UUID, fresh_after: datetime) -> SiteDTO | None:
        found = await self.sites(fresh_after, Site.id == site_id)
        return found[0] if found else None

    async def exists(self, site_id: uuid.UUID) -> bool:
        return await self._session.scalar(select(Site.id).where(Site.id == site_id)) is not None

    async def save(self, site_id: uuid.UUID | None, values: dict[str, Any]) -> uuid.UUID:
        try:
            if site_id is None:
                row = Site(**values)
                self._session.add(row)
                await self._session.flush()
                return row.id
            await self._session.execute(update(Site).where(Site.id == site_id).values(**values))
            return site_id
        except IntegrityError as exc:
            await self._session.rollback()
            raise ConflictError("A site with this name already exists") from exc

    async def in_use(self, site_id: uuid.UUID) -> bool:
        return bool(
            await self._session.scalar(
                select(
                    select(Target.id).where(Target.site_id == site_id).exists()
                    | select(DiscoverySource.id).where(DiscoverySource.site_id == site_id).exists()
                )
            )
        )

    async def delete(self, site_id: uuid.UUID) -> None:
        await self._session.execute(delete(Site).where(Site.id == site_id))

    # ── Engines ──

    async def add_engine(self, values: dict[str, Any]) -> uuid.UUID:
        row = SiteEngine(**values)
        self._session.add(row)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            await self._session.rollback()
            raise ConflictError("Another engine already uses this key") from exc
        return row.id

    async def remove_engine(self, site_id: uuid.UUID, engine_id: uuid.UUID) -> bool:
        result = await self._session.execute(
            delete(SiteEngine).where(SiteEngine.id == engine_id, SiteEngine.site_id == site_id)
        )
        return result.rowcount > 0

    async def allowed(self, engine_ids: list[uuid.UUID]) -> dict[uuid.UUID, SiteEngine]:
        """Those that may be connected: known, and of a site in use."""
        rows = await self._session.scalars(
            select(SiteEngine)
            .join(Site, Site.id == SiteEngine.site_id)
            .where(SiteEngine.id.in_(engine_ids), Site.is_active)
        )
        return {row.id: row for row in rows}

    async def mark(self, engine_ids: list[uuid.UUID], values: dict[str, Any]) -> None:
        await self._session.execute(
            update(SiteEngine).where(SiteEngine.id.in_(engine_ids)).values(**values)
        )

    async def still_connected(self, engine_ids: list[uuid.UUID], now: datetime) -> None:
        """An engine that moved to another gateway is connected there before the old one notes
        that it left: ``connected_at`` is put back then."""
        await self.mark(
            engine_ids,
            {"last_seen_at": now, "connected_at": func.coalesce(SiteEngine.connected_at, now)},
        )

    async def gateway_key(self) -> str | None:
        """The host key of the gateway node seen last (all of them have the same)."""
        return await self._session.scalar(
            text(
                "SELECT host_key FROM ha.gateway_nodes WHERE host_key IS NOT NULL "
                "ORDER BY last_seen DESC LIMIT 1"
            )
        )
