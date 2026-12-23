"""Builds the FastAPI app and runs startup: migrations, vault unseal, first admin, scheduler."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from src.core.config import (
    Settings,
    get_settings,
    pin_dev_audit_legacy_max_seq,
    resolve_jwt_secret,
    resolve_vault_kek,
)
from src.core.db import dispose_engine, init_engine, session_factory
from src.core.migration_runner import run_migrations
from src.core.tenant_database import PLATFORM_MIGRATIONS_DIR
from src.dependencies.activity import ActivityMiddleware
from src.dependencies.identity import build_user_service
from src.dependencies.platform import prepare_tenants
from src.errors.handlers import register_exception_handlers
from src.keys.file_provider import FileKeyProvider
from src.keys.runtime import key_provider, set_key_provider
from src.repositories.audit.audit_event_repository import AuditEventRepository
from src.repositories.keys.kek_canary_repository import KekCanaryRepository
from src.routers.v1 import api_router
from src.scheduler.jobs import build_scheduler
from src.services.keys.kek_canary_service import KekCanaryService
from src.services.platform.tenant_registry import registry

logger = structlog.get_logger(__name__)


def load_key_provider(settings: Settings) -> None:
    """Unseal: load the KEK (and retired KEKs) into the process's key provider."""
    set_key_provider(
        FileKeyProvider.from_base64(resolve_vault_kek(settings), settings.vault_kek_retired)
    )


async def startup(settings: Settings) -> None:
    # Fail fast on missing keys before touching the database.
    resolve_jwt_secret(settings)
    load_key_provider(settings)
    engine = init_engine(settings.database_url, settings.db_pool_size)
    await run_migrations(engine)
    await run_migrations(engine, PLATFORM_MIGRATIONS_DIR)
    registry.reset()
    # Refuse to start with a KEK that cannot open the install's canary (HA_DR.md §6).
    async with session_factory()() as session:
        await KekCanaryService(KekCanaryRepository(session), key_provider()).check()
    async with session_factory()() as session:
        # Before any new (keyed) event: pin where a dev database's legacy chain ends.
        pin_dev_audit_legacy_max_seq(
            settings, await AuditEventRepository(session).last_unkeyed_seq()
        )
        await session.rollback()
        await build_user_service(session).bootstrap_admin(settings)
    await prepare_tenants()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await startup(settings)
        scheduler = elector = None
        if settings.runs_scheduler():
            from src.scheduler.leader import LeaderElector

            elector = LeaderElector(settings)
            elector.start()
            scheduler = build_scheduler(settings, elector)
            scheduler.start()
        logger.info("wardx_started", role=settings.app_role, environment=settings.environment)
        try:
            yield
        finally:
            if scheduler is not None:
                scheduler.shutdown(wait=False)
            if elector is not None:
                await elector.stop()
            await dispose_engine()

    app = FastAPI(
        title="PAMX API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None,
        openapi_url=None if settings.is_production else "/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )

    app.add_middleware(ActivityMiddleware, settings=settings)

    @app.middleware("http")
    async def security_headers(request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    register_exception_handlers(app)

    @app.get("/health", include_in_schema=False)
    async def liveness() -> dict:
        return {"status": "ok"}

    app.include_router(api_router, prefix="/api/v1")
    return app
