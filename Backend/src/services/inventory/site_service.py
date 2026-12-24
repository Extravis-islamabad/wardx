"""Sites: networks PAMX is not on, reached through an engine there (docs/phase1/SITES.md).

An engine only carries connections. It signs in to the gateway with its own key and can do
nothing else there; it is no PAMX user and sees no password.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any

import asyncssh

from src.contracts.dto.inventory.site_dto import EngineSetupDTO, SiteDTO
from src.core.config import Settings
from src.core.context import SYSTEM_ACTOR, Actor
from src.core.tenant import current_tenant
from src.errors.exceptions import AppError, ConflictError, NotFoundError
from src.models import utcnow
from src.repositories.inventory.site_repository import SiteRepository
from src.services.audit.audit_service import AuditService
from src.services.security.alert_service import AlertService

ALERT = "site.offline"
# Longer than a restart of the gateway or of the engine's machine's network takes.
_OFFLINE_AFTER = timedelta(minutes=3)


class InvalidEngineKey(AppError):
    status_code = 422
    code = "invalid_key"


def engine_login(engine_id: uuid.UUID) -> str:
    """The SSH user name of an engine at the gateway."""
    tenant = current_tenant()
    return f"{'' if tenant.is_default else f'{tenant.slug}/'}engine.{engine_id}"


def read_key(text: str) -> tuple[str, str]:
    """(public key, fingerprint) of a pasted public key."""
    if "PRIVATE KEY" in text:
        raise InvalidEngineKey(
            "This is the private key. It must stay on the engine's machine: make a new pair "
            "and paste the .pub file"
        )
    try:
        key = asyncssh.import_public_key(text.strip())
    except (asyncssh.KeyImportError, ValueError) as exc:
        raise InvalidEngineKey("This is not an SSH public key") from exc
    return key.export_public_key("openssh").decode().strip(), key.get_fingerprint("sha256")


class SiteService:
    def __init__(
        self, repo: SiteRepository, audit: AuditService, alerts: AlertService, settings: Settings
    ) -> None:
        self._repo = repo
        self._audit = audit
        self._alerts = alerts
        self._settings = settings

    def _fresh_after(self) -> datetime:
        return utcnow() - timedelta(seconds=self._settings.gateway_lost_seconds)

    async def list(self) -> list[SiteDTO]:
        return await self._repo.sites(self._fresh_after())

    async def get(self, site_id: uuid.UUID) -> SiteDTO:
        site = await self._repo.site(site_id, self._fresh_after())
        if site is None:
            raise NotFoundError("Site not found")
        return site

    async def save(
        self, actor: Actor, site_id: uuid.UUID | None, values: dict[str, Any]
    ) -> SiteDTO:
        if site_id:
            await self.get(site_id)
        saved = await self._repo.save(site_id, values)
        await self._record(actor, "site.update" if site_id else "site.create", saved, values)
        return await self.get(saved)

    async def delete(self, actor: Actor, site_id: uuid.UUID) -> None:
        site = await self.get(site_id)
        if await self._repo.in_use(site_id):
            raise ConflictError(
                f"{site.name} is still in use: move its assets and discovery sources first"
            )
        await self._alerts.clear(ALERT, site_id)
        await self._repo.delete(site_id)
        await self._record(actor, "site.delete", site_id, {"name": site.name})

    async def _record(
        self, actor: Actor, action: str, site_id: uuid.UUID, details: dict[str, Any]
    ) -> None:
        await self._audit.record(
            actor, action, object_type="site", object_id=site_id, details=details
        )
        await self._repo.commit()

    # ── Engines ──

    async def add_engine(
        self, actor: Actor, site_id: uuid.UUID, name: str, public_key: str
    ) -> SiteDTO:
        await self.get(site_id)
        key, fingerprint = read_key(public_key)
        await self._repo.add_engine(
            {"site_id": site_id, "name": name, "public_key": key, "fingerprint": fingerprint}
        )
        await self._record(
            actor, "site.engine_add", site_id, {"engine": name, "fingerprint": fingerprint}
        )
        return await self.get(site_id)

    async def remove_engine(
        self, actor: Actor, site_id: uuid.UUID, engine_id: uuid.UUID
    ) -> SiteDTO:
        """The gateway ends its connection within seconds."""
        site = await self.get(site_id)
        engine = next((e for e in site.engines if e.id == engine_id), None)
        if engine is None:
            raise NotFoundError("Engine not found")
        await self._repo.remove_engine(site_id, engine_id)
        await self._record(
            actor,
            "site.engine_remove",
            site_id,
            {"engine": engine.name, "fingerprint": engine.fingerprint},
        )
        return await self.get(site_id)

    async def setup(self, site_id: uuid.UUID, engine_id: uuid.UUID) -> EngineSetupDTO:
        site = await self.get(site_id)
        if engine_id not in {e.id for e in site.engines}:
            raise NotFoundError("Engine not found")
        host, port = self._settings.gateway_public_host, self._settings.gateway_port
        key = await self._repo.gateway_key()
        name = host if port == 22 else f"[{host}]:{port}"
        return EngineSetupDTO(engine_login(engine_id), host, port, key and f"{name} {key}")

    # ── The gateway ──

    async def admit(self, engine_id: uuid.UUID, fingerprint: str) -> uuid.UUID | None:
        """The site of the engine with this key, or None."""
        engine = (await self._repo.allowed([engine_id])).get(engine_id)
        return engine.site_id if engine and engine.fingerprint == fingerprint else None

    async def connected(self, engine_id: uuid.UUID, site_id: uuid.UUID, address: str) -> None:
        now = utcnow()
        await self._repo.mark(
            [engine_id], {"connected_at": now, "last_seen_at": now, "remote_address": address}
        )
        await self._record(
            SYSTEM_ACTOR,
            "site.engine_connected",
            site_id,
            {"engine_id": str(engine_id), "address": address},
        )

    async def disconnected(self, engine_id: uuid.UUID, site_id: uuid.UUID) -> None:
        await self._repo.mark([engine_id], {"connected_at": None})
        await self._record(
            SYSTEM_ACTOR, "site.engine_disconnected", site_id, {"engine_id": str(engine_id)}
        )

    async def seen(self, engine_ids: Iterable[uuid.UUID]) -> set[uuid.UUID]:
        """Note that these are connected; those that still may be."""
        allowed = list(await self._repo.allowed(list(engine_ids)))
        await self._repo.still_connected(allowed, utcnow())
        await self._repo.commit()
        return set(allowed)

    # ── The scheduler ──

    async def watch(self) -> int:
        """One alert for a site that lost its last engine, taken back when one returns."""
        now, changed = utcnow(), 0
        for site in await self.list():
            seen = [e.last_seen_at for e in site.engines if e.last_seen_at]
            down = site.is_active and bool(seen) and max(seen) < now - _OFFLINE_AFTER
            if down and site.offline_since is None:
                await self._alerts.raise_alert(
                    SYSTEM_ACTOR,
                    kind=ALERT,
                    message=f"No engine of the remote network {site.name} is connected: "
                    "PAMX cannot reach "
                    f"its {site.target_count} assets",
                    object_type="site",
                    object_id=site.id,
                )
                await self._repo.save(site.id, {"offline_since": max(seen)})
            elif not down and site.offline_since is not None:
                await self._alerts.clear(ALERT, site.id)
                await self._repo.save(site.id, {"offline_since": None})
            else:
                continue
            changed += 1
        await self._repo.commit()
        return changed
