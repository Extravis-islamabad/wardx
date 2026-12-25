"""Background jobs (APP_ROLE api / scheduler).

With a leader elector (src/scheduler/leader.py, HA_DR.md §4) only the leader runs
jobs. Each tick still takes its own advisory lock and skips if another process holds
it, so even a brief overlap during a leadership change does not double the work.
"""

from __future__ import annotations

import asyncio
import functools
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import TYPE_CHECKING, Any

import structlog
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from src.contracts.dto.rotation.rotation_dto import AFTER_USE, SCHEDULE
from src.core.config import Settings, get_settings
from src.core.tenant import DEFAULT_TENANT, TenantContext, current_tenant, tenant_scope
from src.dependencies.access import build_checkout_service
from src.dependencies.directory import build_directory_sync_service
from src.dependencies.discovery import run_due_discovery
from src.dependencies.event_rules import run_event_rules
from src.dependencies.health import build_cluster_service
from src.dependencies.key_rotation import rewrap_keys
from src.dependencies.log_receivers import send_audit_trail
from src.dependencies.mail import send_mail
from src.dependencies.push import send_pushes
from src.dependencies.reports import run_due_reports
from src.dependencies.rotation import (
    build_dependency_worker,
    build_rotation_scheduler_service,
    build_rotation_worker,
)
from src.dependencies.sites import watch_sites
from src.dependencies.tickets import write_ticket_notes
from src.errors.exceptions import ConflictError
from src.models import utcnow
from src.services.platform.tenant_registry import registry

if TYPE_CHECKING:
    from src.scheduler.leader import LeaderElector

logger = structlog.get_logger(__name__)

_TENANTS_AT_ONCE = 8
_REWRAP_AFTER = timedelta(minutes=10)


async def cluster_check() -> dict[str, Any] | None:
    """Degraded synchronous replication and DR lag: conditions and alerts (HA_DR.md)."""
    async with DEFAULT_TENANT.session_factory()() as session:
        try:
            return await build_cluster_service(session).check()
        except Exception:
            logger.exception("cluster_check_failed")
            await session.rollback()
            return None


async def expiry_sweep() -> None:
    async with current_tenant().session_factory()() as session:
        try:
            result = await build_checkout_service(session).sweep()
        except Exception:
            logger.exception("expiry_sweep_failed")
            await session.rollback()
            return
        if result is None:
            await session.rollback()  # another scheduler holds the sweep lock
            return
        if any(result.values()):
            logger.info("expiry_sweep", **result)


async def directory_sync_tick() -> None:
    """Every minute: run the directory sync if its interval has passed."""
    async with current_tenant().session_factory()() as session:
        try:
            service = build_directory_sync_service(session)
            if not await service.sync_due():
                return
            result = await service.run_sync()
        except ConflictError:
            await session.rollback()  # another node is syncing, or it was just switched off
            return
        except Exception:
            logger.exception("directory_sync_failed")
            await session.rollback()
            return
        logger.info(
            "directory_sync",
            status=result.status,
            checked=result.checked,
            disabled=len(result.disabled),
            role_changes=len(result.role_changes),
        )


# Automatic rotations wait while the DR replica lags (HA_DR.md §6.1). On-demand rotation
# (manual, reconcile, compromise) still runs, with a warning; verifies change nothing.
DR_PAUSED_REASONS = frozenset({SCHEDULE, AFTER_USE})


async def dr_rotation_paused(settings: Settings) -> bool:
    """With a DR site configured: refresh the DR lag condition (alert raised or cleared)
    and say whether scheduled rotation must pause. Fails safe: an error pauses."""
    if not settings.dr_site_configured:
        return False
    # The replica carries every company's database; the alert goes to the default one.
    with tenant_scope(DEFAULT_TENANT):
        async with DEFAULT_TENANT.session_factory()() as session:
            try:
                service = build_cluster_service(session, settings)
                return bool((await service.check())["rotation_paused"])
            except Exception:
                logger.exception("dr_lag_check_failed")
                await session.rollback()
                return True


async def rotation_tick(settings: Settings | None = None) -> dict[str, int]:
    """Rotation housekeeping, then run due jobs (ROTATION.md sections 4 to 6).

    The empty-password scan and release checks touch no device and always run. Due
    rotations and verifies are queued only while WARDX_ROTATION_ENABLED is on, and the
    engine refuses every job (without connecting) while either switch is off.
    """
    settings = settings or get_settings()
    sessions = current_tenant().session_factory()
    result: dict[str, int] = {}
    paused = await dr_rotation_paused(settings)
    for name, step in (
        ("scan", lambda s: s.scan_empty_passwords()),
        ("release", lambda s: s.release_waiting()),
        (
            "enqueue",
            lambda s: s.enqueue_due(
                enabled=settings.rotation_enabled,
                jitter_seconds=settings.rotation_jitter_seconds,
                rotations_paused=paused,
            ),
        ),
    ):
        async with sessions() as session:
            try:
                out = await step(build_rotation_scheduler_service(session))
            except Exception:
                logger.exception("rotation_tick_failed", step=name)
                await session.rollback()
                continue
        if isinstance(out, dict):
            result.update({f"{name}_{k}": v for k, v in out.items()})
        else:
            result[name] = out
    hold = DR_PAUSED_REASONS if paused else frozenset()
    result["ran"] = await build_rotation_worker(settings).run_once(hold)
    result["dependencies"] = await build_dependency_worker(settings).run_due()
    result["dr_paused"] = int(paused)
    if any(result.values()):
        logger.info("rotation_tick", **result)
    return result


async def gateway_sweep(settings: Settings | None = None) -> int:
    """End the sessions of gateway nodes whose heartbeat is stale (HA_DR.md §5)."""
    from src.dependencies.sessions import build_gateway_node_service
    from src.services.session_recordings.recording_objects import salvage
    from src.storage.object_store import build_object_store

    settings = settings or get_settings()
    store = build_object_store(settings)

    async def _salvage(lost) -> dict:
        return await salvage(store, lost.id)

    async with current_tenant().session_factory()() as session:
        try:
            ended = await build_gateway_node_service(session).sweep_lost(
                settings.gateway_lost_seconds, _salvage
            )
        except Exception:
            logger.exception("gateway_sweep_failed")
            await session.rollback()
            return 0
    if ended:
        logger.warning("gateway_sweep", ended=ended)
    return ended


def every_tenant(job: Callable[..., Awaitable[Any]]) -> Callable[..., Awaitable[None]]:
    """Run ``job`` once in each active company, a few at a time: one with a long rotation
    queue or an unreachable database does not hold up the rest."""

    @functools.wraps(job)
    async def run(*args: Any, **kwargs: Any) -> None:
        slots = asyncio.Semaphore(_TENANTS_AT_ONCE)

        async def one(tenant: TenantContext) -> None:
            async with slots:
                with tenant_scope(tenant):
                    try:
                        await job(*args, **kwargs)
                    except Exception:
                        logger.exception("job_failed", job=job.__name__, tenant=tenant.slug)

        await asyncio.gather(*(one(t) for t in await registry.contexts()))

    return run


def leader_only(
    elector: LeaderElector | None, job: Callable[..., Awaitable[Any]]
) -> Callable[..., Awaitable[Any]]:
    """Run ``job`` only while this node is the scheduler leader (always without an elector)."""

    @functools.wraps(job)
    async def run(*args: Any, **kwargs: Any) -> Any:
        if elector is not None and not elector.is_leader:
            return None
        return await job(*args, **kwargs)

    return run


def build_scheduler(settings: Settings, elector: LeaderElector | None = None) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler(timezone="UTC")
    scheduler.add_job(
        leader_only(elector, cluster_check),
        "interval",
        seconds=settings.cluster_check_seconds,
        id="cluster_check",
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        leader_only(elector, every_tenant(gateway_sweep)),
        "interval",
        seconds=max(settings.gateway_heartbeat_seconds, 2),
        kwargs={"settings": settings},
        id="gateway_sweep",
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        leader_only(elector, every_tenant(expiry_sweep)),
        "interval",
        seconds=settings.expiry_sweep_seconds,
        id="expiry_sweep",
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        leader_only(elector, every_tenant(directory_sync_tick)),
        "interval",
        seconds=60,
        id="directory_sync",
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        leader_only(elector, every_tenant(rotation_tick)),
        "interval",
        seconds=settings.rotation_tick_seconds,
        # The settings this scheduler was built with, not whatever get_settings() returns
        # at tick time: switches, jitter and worker limits must match the scheduler.
        kwargs={"settings": settings},
        id="rotation",
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        leader_only(elector, every_tenant(run_due_discovery)),
        "interval",
        seconds=20,
        kwargs={"settings": settings},
        id="discovery",
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        leader_only(elector, every_tenant(run_due_reports)),
        "interval",
        seconds=20,
        id="reports",
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        leader_only(elector, every_tenant(run_event_rules)),
        "interval",
        seconds=10,
        id="event_rules",
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        leader_only(elector, every_tenant(send_mail)),
        "interval",
        seconds=10,
        id="mail",
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        leader_only(elector, every_tenant(send_pushes)),
        "interval",
        seconds=5,
        id="push",
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        leader_only(elector, every_tenant(send_audit_trail)),
        "interval",
        seconds=5,
        id="log_receivers",
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        leader_only(elector, every_tenant(write_ticket_notes)),
        "interval",
        seconds=15,
        id="ticket_notes",
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        leader_only(elector, every_tenant(watch_sites)),
        "interval",
        seconds=30,
        id="sites",
        max_instances=1,
        coalesce=True,
    )
    scheduler.add_job(
        leader_only(elector, every_tenant(rewrap_keys)),
        "interval",
        seconds=60,
        # An update restarts one process after another: until all run this version, one could
        # meet a secret under a key it does not know yet.
        next_run_time=utcnow() + _REWRAP_AFTER,
        id="rewrap_keys",
        max_instances=1,
        coalesce=True,
    )
    return scheduler
