"""Readiness: the database answers and the vault is unsealed."""

from __future__ import annotations

import structlog

from src.keys.provider import KeyProviderError
from src.keys.runtime import key_provider
from src.repositories.health.health_repository import HealthRepository

logger = structlog.get_logger(__name__)


class HealthService:
    def __init__(self, repo: HealthRepository) -> None:
        self._repo = repo

    async def readiness(self) -> dict[str, str]:
        """Raises when the database is unreachable or the vault is sealed."""
        await self._repo.ping()
        provider = key_provider()  # raises when the vault is sealed
        try:
            await provider.health()
        except KeyProviderError as exc:
            # The keys in use are in memory: this node still does everything it did, so taking
            # it out of service would only make matters worse.
            logger.error("master_key_unreachable", error=str(exc))
            return {"database": "ok", "vault": "unsealed; master key unreachable"}
        return {"database": "ok", "vault": "unsealed"}
