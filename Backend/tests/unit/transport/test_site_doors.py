"""What does not need an engine: tickets, and telling a silent service from a closed port."""

from __future__ import annotations

import asyncio
import ssl
import uuid

import pytest

from src.core.config import get_settings
from src.transport import network_scan, sites
from tests.tls_support import make_cert


def test_a_ticket_is_signed_and_short_lived(monkeypatch):
    settings = get_settings()
    ticket = sites.ticket(settings, (uuid.uuid4(), uuid.uuid4()), "10.0.0.5", 22)
    assert sites.read_ticket(settings, ticket)["host"] == "10.0.0.5"
    with pytest.raises(ValueError, match="signed"):
        sites.read_ticket(settings, ticket.replace(b"10.0.0.5", b"10.0.0.6"))
    now = sites.time.time()
    monkeypatch.setattr(sites.time, "time", lambda: now + 60)
    with pytest.raises(ValueError, match="old"):
        sites.read_ticket(settings, ticket)


async def test_services_that_wait_are_asked(monkeypatch, tmp_path):
    monkeypatch.setattr(network_scan, "_ANSWER_SECONDS", 0.5)

    async def after_its_first_line(reader, writer):
        if await reader.read(100):
            writer.write(b"S")

    async def silent(reader, writer):
        await reader.read(-1)

    cert = make_cert("dc.test")
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    (tmp_path / "c.pem").write_text(cert.cert_pem)
    (tmp_path / "k.pem").write_text(cert.key_pem)
    tls.load_cert_chain(tmp_path / "c.pem", tmp_path / "k.pem")

    async def ask(handler, port: int, context=None) -> bool:
        server = await asyncio.start_server(handler, "127.0.0.1", 0, ssl=context)
        reader, writer = await asyncio.open_connection(*server.sockets[0].getsockname())
        try:
            return await network_scan._answers(port, reader, writer)
        finally:
            writer.close()
            server.close()

    for port in (1433, 3389, 5432):
        assert await ask(after_its_first_line, port)
    assert await ask(silent, 636, tls)
    assert not await ask(silent, 5432)
