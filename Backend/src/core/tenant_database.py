"""Creates and migrates a company's database, on the main database's server."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from src.core.db import get_engine, tenant_engine
from src.core.migration_runner import MIGRATIONS_DIR, run_migrations
from src.errors.exceptions import ConflictError

PLATFORM_MIGRATIONS_DIR: Path = MIGRATIONS_DIR / "platform"
_NOT_ALLOWED = "42501"  # insufficient_privilege


async def create_database(name: str) -> None:
    """Does nothing when it exists already (an earlier attempt that stopped half way)."""
    async with get_engine().connect() as conn:
        conn = await conn.execution_options(isolation_level="AUTOCOMMIT")
        if await conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": name}):
            return
        quoted = conn.dialect.identifier_preparer.quote_identifier(name)
        try:
            await conn.execute(text(f"CREATE DATABASE {quoted}"))
        except DBAPIError as exc:
            if getattr(exc.orig, "sqlstate", None) == _NOT_ALLOWED:
                raise ConflictError(
                    "PAMX's database user may not create databases. Give it CREATEDB, then "
                    "try again"
                ) from exc
            raise


async def migrate_database(name: str) -> None:
    await run_migrations(tenant_engine(name))
