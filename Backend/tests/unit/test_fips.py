"""FIPS mode: what PAMX chooses itself. CI also runs the tests in the image."""

from __future__ import annotations

import asyncio

import asyncssh
import pytest

from src.core import fips, security
from src.core.config import get_settings
from src.services.identity.second_step_service import InvalidSecondStep, checked
from src.vault import extra_lock


@pytest.fixture
def mode(monkeypatch):
    monkeypatch.setattr(get_settings(), "fips_mode", True)


async def test_passwords_move_between_the_two_hashes(monkeypatch):
    monkeypatch.setattr(get_settings(), "fips_mode", False)
    before = await security.hash_password("Correct-Horse-1")
    assert before.startswith("$argon2id$") and not security.needs_rehash(before)

    monkeypatch.setattr(get_settings(), "fips_mode", True)
    assert await security.verify_password(before, "Correct-Horse-1")
    assert security.needs_rehash(before)
    after = await security.hash_password("Correct-Horse-1")
    assert after.startswith("$pbkdf2-sha256$600000$") and not security.needs_rehash(after)
    assert after != await security.hash_password("Correct-Horse-1")

    monkeypatch.setattr(get_settings(), "fips_mode", False)
    assert await security.verify_password(after, "Correct-Horse-1")
    assert not await security.verify_password(after, "Correct-Horse-2")
    assert security.needs_rehash(after)


def test_lock_passwords_open_in_either_mode(monkeypatch):
    monkeypatch.setattr(get_settings(), "fips_mode", False)
    outside = extra_lock.seal_with_password("a lock password", b"key", b"me")
    monkeypatch.setattr(get_settings(), "fips_mode", True)
    inside = extra_lock.seal_with_password("a lock password", b"key", b"me")
    assert (outside[:1], inside[:1]) == (b"\x01", b"\x02")
    assert extra_lock.open_with_password("a lock password", outside, b"me") == b"key"
    monkeypatch.setattr(get_settings(), "fips_mode", False)
    assert extra_lock.open_with_password("a lock password", inside, b"me") == b"key"


async def test_ssh_offers_only_approved_algorithms(mode):
    key = asyncssh.generate_private_key("ecdsa-sha2-nistp256")
    server = await asyncssh.listen("127.0.0.1", 0, server_host_keys=[key], **fips.ssh_algorithms())
    port = server.sockets[0].getsockname()[1]
    try:
        seen = await asyncssh.get_server_host_key("127.0.0.1", port, **fips.ssh_kex())
        assert seen.get_fingerprint() == key.get_fingerprint()
        for refused in (
            {"kex_algs": ["curve25519-sha256"]},
            {"encryption_algs": ["chacha20-poly1305@openssh.com"]},
            {"mac_algs": ["hmac-sha1"], "encryption_algs": ["aes256-ctr"]},
        ):
            # On the module, asyncssh does not even know them.
            with pytest.raises((asyncssh.KeyExchangeFailed, ValueError)):
                await asyncio.wait_for(
                    asyncssh.connect("127.0.0.1", port, known_hosts=None, config=None, **refused),
                    10,
                )
    finally:
        server.close()


def test_no_radius(mode):
    with pytest.raises(InvalidSecondStep, match="MD5"):
        checked({"kind": "radius", "servers": ["10.0.0.1"]})


def test_the_mode_needs_the_module(mode, monkeypatch):
    monkeypatch.setattr(fips, "module_active", lambda: False)
    with pytest.raises(RuntimeError, match="FIPS=1"):
        fips.check()
    monkeypatch.setattr(fips, "module_active", lambda: True)
    fips.check()
