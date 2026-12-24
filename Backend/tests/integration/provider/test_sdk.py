"""The Python SDK (sdk/python) against the real API over a real connection."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest
import uvicorn

from tests.integration.provider.provider_support import (
    DEVICE_PASSWORD,
    create_app,
    fetchable,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "sdk" / "python"))
from pamx import Client, Refused  # noqa: E402

pytestmark = pytest.mark.asyncio(loop_scope="session")


@pytest.fixture
async def url(app):
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=0, lifespan="off", log_level="warning")
    )
    server.install_signal_handlers = lambda: None
    task = asyncio.create_task(server.serve())
    while not server.started:  # noqa: ASYNC110
        await asyncio.sleep(0.05)
    yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    server.should_exit = True
    await task


async def test_the_sdk_fetches_from_the_real_api(url, client, admin):
    created = await create_app(client, admin, ip="127.0.0.1")
    _, target, account = await fetchable(client, admin, created)
    pamx = Client(url, **created.creds())
    found = await asyncio.to_thread(pamx.get, target["name"])
    assert (found.username, found.password) == ("netadmin", DEVICE_PASSWORD)
    assert (found.address, found.max_cache_seconds) == (target["address"], 300)
    by_id = await asyncio.to_thread(pamx.get_account, account["id"])
    assert by_id.version_id == found.version_id
    with pytest.raises(Refused) as refused:
        await asyncio.to_thread(pamx.get, "no-such-target")
    assert refused.value.code == "credential_not_found"
    with pytest.raises(Refused) as refused:
        await asyncio.to_thread(Client(url, created.creds()["client_id"], "wrong").check)
    assert refused.value.code == "invalid_client"
