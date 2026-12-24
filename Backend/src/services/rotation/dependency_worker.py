"""Gives dependencies their account's new password.

Nothing is queued when a password changes: whatever holds another version than the current,
proven one is due. So a crash loses nothing, and a password stored by hand is passed on too,
once a verify has shown that it is right. Three failures raise an alert and stop the attempts
until somebody asks again or the password changes once more.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Callable
from datetime import timedelta

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.contracts.dto.rotation.dependency_dto import MAX_ATTEMPTS, DependencyDTO
from src.core.context import SYSTEM_ACTOR
from src.models import utcnow
from src.repositories.rotation.dependency_repository import DependencyRepository
from src.repositories.rotation.rotation_account_repository import RotationAccountRepository
from src.rotation.drivers.base import Credential, DriverError, Identity, Outcome, StepResult
from src.services.audit.audit_service import AuditService
from src.services.inventory.account_service import ACCOUNT_SECRET
from src.services.rotation.dependency_hosts import DependencyHosts, Runner
from src.services.security.alert_service import AlertService
from src.services.sessions.host_key_service import HostKeyService
from src.services.vault.vault_service import VaultService

logger = structlog.get_logger(__name__)

ALERT = "rotation.dependency_failed"
_BACKOFF_SECONDS = (60, 300)
# At most this many in one tick, so that a large set does not hold up the next rotation.
_PER_TICK = 40


class DependencyUpdater:
    """One session's work on one dependency."""

    def __init__(
        self,
        dependencies: DependencyRepository,
        accounts: RotationAccountRepository,
        vault: VaultService,
        audit: AuditService,
        alerts: AlertService,
        host_keys: HostKeyService,
        hosts: DependencyHosts,
    ) -> None:
        self._dependencies = dependencies
        self._accounts = accounts
        self._vault = vault
        self._audit = audit
        self._alerts = alerts
        self._host_keys = host_keys
        self._hosts = hosts

    async def next(self, skip: set[uuid.UUID]) -> uuid.UUID | None:
        """Bring the next one up to date; its id, or None when nothing is due."""
        dep = await self._dependencies.claim(utcnow(), skip=skip)
        if dep is None:
            return None
        account = await self._accounts.get(dep.account_id)
        via = await self._accounts.get(dep.via_account_id) if dep.via_account_id else None
        if via is not None and via.rotation_status != "idle":
            return dep.id  # its own password is changing: not a failure, look again next tick
        host = await self._accounts.target(dep.target_id)
        runner = Runner(account, await self._accounts.target_of(account.id))
        why = self._hosts.refusal(host, via)
        if why:
            result, down = StepResult(Outcome.REFUSED, why), dep.needs_start
        else:
            result, down = await self._send(dep, runner, host, via)
        await self._finish(dep, runner, result, down)
        return dep.id

    async def _send(self, dep: DependencyDTO, runner: Runner, host, via) -> tuple[StepResult, bool]:
        async def secret(account) -> str:
            return await self._vault.read(
                owner_type=ACCOUNT_SECRET, owner_id=account.id, version=account.secret_version
            )

        await self._audit.record(
            SYSTEM_ACTOR,
            "dependency.sign_in",
            object_type="account",
            object_id=via.id,
            safe_id=via.safe_id,
            details={"for_account_id": str(runner.account.id), "dependency": dep.label},
        )
        login = Credential(via.username, await secret(via))
        new = await secret(runner.account)
        try:
            return await self._hosts.update(
                runner,
                host,
                login,
                (dep.kind, dep.name),
                new,
                restart=dep.restart,
                start=dep.needs_start,
            )
        except DriverError as exc:
            if (
                exc.result.outcome == Outcome.HOST_KEY_MISMATCH
                and exc.result.identity == Identity.SSH
            ):
                await self._host_keys.record_mismatch(
                    SYSTEM_ACTOR,
                    host.id,
                    presented=exc.result.presented_fingerprint,
                    source="dependency",
                )
            return exc.result, dep.needs_start

    async def _finish(
        self, dep: DependencyDTO, runner: Runner, result: StepResult, down: bool
    ) -> None:
        now, version = utcnow(), dep.secret_version
        attempts = 0 if result.ok else dep.tried + 1
        await self._dependencies.update(
            dep.id,
            {
                "applied_version": version if result.ok else dep.applied_version,
                "tried_version": version,
                "attempts": attempts,
                "not_before": now
                + timedelta(seconds=_BACKOFF_SECONDS[min(attempts, len(_BACKOFF_SECONDS)) - 1]),
                "needs_start": down,
                "detail": (result.detail or str(result.outcome))[:600],
                "updated_at": now,
            },
        )
        details = {
            "dependency": dep.label,
            "version": version,
            "account_id": str(dep.account_id),
            "safe_id": str(runner.account.safe_id),
        }
        await self._audit.record(
            SYSTEM_ACTOR,
            "dependency.updated" if result.ok else "dependency.update_failed",
            object_type="account",
            object_id=dep.account_id,
            safe_id=runner.account.safe_id,
            outcome="success" if result.ok else "failure",
            details={**details, "detail": result.detail},
        )
        if result.ok:
            await self._alerts.clear(ALERT, dep.id)
        elif attempts == MAX_ATTEMPTS:
            await self._alerts.raise_alert(
                SYSTEM_ACTOR,
                kind=ALERT,
                message=f"The {dep.label} did not get the new password of "
                f"{runner.account.username}: {result.detail}",
                object_type="account_dependency",
                object_id=dep.id,
                details=details,
            )


class DependencyWorker:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        updater: Callable[[AsyncSession], DependencyUpdater],
        *,
        enabled: bool,
        pool_size: int = 4,
    ) -> None:
        self._sessions = sessions
        self._updater = updater
        self._enabled = enabled
        self._pool_size = pool_size

    async def run_due(self) -> int:
        """Update everything due, a few at a time. How many were tried."""
        if not self._enabled:
            return 0
        seen: set[uuid.UUID] = set()

        async def work() -> None:
            while len(seen) < _PER_TICK:
                async with self._sessions() as session:
                    try:
                        done = await self._updater(session).next(seen)
                        await session.commit()
                    except Exception:
                        logger.exception("dependency_update_crashed")
                        await session.rollback()
                        return
                if done is None:
                    return
                seen.add(done)

        await asyncio.gather(*(work() for _ in range(self._pool_size)))
        return len(seen)
