"""The desktop client (Frontend/clients/desktop-client) against a real API and a real gateway.

Windows only: WARDX_TEST_CLIENT is its Tests.exe (build.ps1 -Tests).
"""

from __future__ import annotations

import asyncio
import os
import socket

import pytest
import uvicorn

from tests.conftest import ADMIN_PASSWORD, DEVICE_USER
from tests.integration.test_gateway import _latest_session, _wait_closed

CLIENT = os.environ.get("WARDX_TEST_CLIENT")
pytestmark = [
    pytest.mark.asyncio(loop_scope="session"),
    pytest.mark.skipif(not CLIENT, reason="WARDX_TEST_CLIENT is not set"),
]


async def _run(*args: str) -> tuple[int, str]:
    process = await asyncio.create_subprocess_exec(
        CLIENT, *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
    )
    try:
        async with asyncio.timeout(90):
            said, _ = await process.communicate()
    finally:
        if process.returncode is None:
            process.kill()
    return process.returncode, said.decode(errors="replace")


@pytest.fixture
async def server(app):
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    running = uvicorn.Server(uvicorn.Config(app, port=port, log_level="warning", lifespan="off"))
    task = asyncio.create_task(running.serve())
    while not running.started:  # noqa: ASYNC110 - uvicorn has no event for it
        await asyncio.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    running.should_exit = True
    await task


async def test_it_connects_and_takes_a_password_and_gives_it_back(server, gateway):
    assert await _run("live", server, "admin", ADMIN_PASSWORD) == (0, "ALL OK\r\n")


async def test_a_terminal_opens_signed_in_and_knows_the_gateway(
    client, admin, lab, gateway, tmp_path
):
    info = (await client.get("/gateway/info", headers=lab["user_headers"])).json()["data"]
    assert info["host_key"].startswith("ssh-")
    login = info["login_format"]
    for name, value in (("you", "netops1"), ("account", DEVICE_USER), ("target", "fake-rtr")):
        login = login.replace(f"<{name}>", value)

    async def terminal(host_key: str, once: str) -> asyncio.Task:
        return asyncio.create_task(
            _run("ssh", "127.0.0.1", str(gateway.port), login, once, host_key, str(tmp_path))
        )

    once = await client.post("/auth/gateway-password", headers=lab["user_headers"])
    running = await terminal(info["host_key"], once.json()["data"]["password"])
    async with asyncio.timeout(30):
        while running.done() is False:
            try:
                row = await _latest_session("netops1")
            except Exception:  # noqa: BLE001 - none yet
                row = {}
            if row.get("status") == "active":
                break
            await asyncio.sleep(0.2)
    assert not running.done(), running.result()
    await client.post(f"/sessions/{row['id']}/terminate", headers=admin)
    await running
    assert (await _wait_closed("netops1"))["status"] == "terminated"
