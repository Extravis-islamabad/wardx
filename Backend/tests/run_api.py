"""The API with a PostgreSQL of its own, for trying a client against: the browser extension's test
(Frontend/clients/browser-extension/tests/e2e.mjs). From Backend: python -m tests.run_api"""

from __future__ import annotations

import base64
import os
import secrets
import tempfile

import pgserver
import uvicorn

from tests.conftest import ADMIN_PASSWORD


def main() -> None:
    work = tempfile.mkdtemp(prefix="pamx-api-")
    server = pgserver.get_server(f"{work}/pg", cleanup_mode="stop")
    server.psql("CREATE DATABASE wardx_test;")
    url = server.get_uri("wardx_test").replace("postgresql://", "postgresql+asyncpg://", 1)
    os.environ.update(
        WARDX_RECORDING_DIR=work,
        WARDX_ENVIRONMENT="test",
        WARDX_DATABASE_URL=url,
        WARDX_JWT_SECRET=secrets.token_urlsafe(48),
        WARDX_VAULT_KEK=base64.b64encode(secrets.token_bytes(32)).decode(),
        WARDX_BOOTSTRAP_ADMIN_USERNAME="admin",
        WARDX_BOOTSTRAP_ADMIN_PASSWORD=ADMIN_PASSWORD,
        WARDX_APP_ROLE="api_only",
    )
    from src.core.app_factory import create_app

    uvicorn.run(create_app(), host="127.0.0.1", port=8765, log_level="warning")


if __name__ == "__main__":
    main()
