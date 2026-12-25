"""The master key in an HSM: SoftHSM2 on GitHub (WARDX_TEST_HSM names its library), whose token
"pamx" the workflow makes."""

from __future__ import annotations

import os
import uuid

import pytest

from src.core import fips
from src.core.config import get_settings
from src.core.db import session_factory
from src.keys.hsm_provider import HsmKeyProvider, HsmSettings
from src.keys.load import provider_from
from src.keys.provider import KeyIntegrityError, KeyProviderError, WrappedKey
from src.keys.runtime import key_provider, set_key_provider
from src.repositories.keys.kek_canary_repository import KekCanaryRepository
from src.services.keys import tenant_key_service
from src.services.keys.kek_canary_service import KekCanaryService, KekMismatch
from tests.integration.tenant_support import add_company
from tests.integration.test_key_rotation import (
    _chain_is_whole,
    _keys,
    _read,
    _store,
    _store_as_before,
    rewrap_keys,
)

MODULE = os.environ.get("WARDX_TEST_HSM", "")
PIN = "12345678"  # gitleaks:allow
pytestmark = [
    pytest.mark.asyncio(loop_scope="session"),
    pytest.mark.skipif(not MODULE, reason="needs an HSM (WARDX_TEST_HSM)"),
]


def _hsm(key: str, *, token: str = "pamx") -> HsmKeyProvider:  # noqa: S107
    return HsmKeyProvider(HsmSettings(MODULE, token, key, PIN))


async def _made() -> HsmKeyProvider:
    hsm = _hsm(f"master-{uuid.uuid4().hex[:8]}")
    await hsm.create_key()
    return hsm


async def test_what_it_wraps_opens_only_as_it_was(app):
    hsm = await _made()
    key, wrapped = await hsm.generate(b"for this")
    assert len(key) == 32 and wrapped.key_id == hsm.active_key_id
    assert await hsm.unwrap(wrapped, b"for this") == key
    with pytest.raises(KeyIntegrityError):
        await hsm.unwrap(wrapped, b"for that")
    broken = bytes([wrapped.blob[0] ^ 1]) + wrapped.blob[1:]
    with pytest.raises(KeyIntegrityError):
        await hsm.unwrap(WrappedKey(wrapped.key_id, wrapped.nonce, broken), b"for this")
    # It goes on after a refusal, and after losing its login.
    hsm._session.close()
    assert await hsm.unwrap(wrapped, b"for this") == key


async def test_the_key_stays_in_it(app):
    import pkcs11

    hsm = await _made()
    await hsm.health()
    key = hsm._found[hsm.active_key_id.removeprefix("hsm:")]
    assert key[pkcs11.Attribute.SENSITIVE] and not key[pkcs11.Attribute.EXTRACTABLE]
    with pytest.raises(pkcs11.PKCS11Error):
        key[pkcs11.Attribute.VALUE]
    with pytest.raises(KeyProviderError, match="already"):
        await hsm.create_key()


async def test_wrong_settings_say_what_is_wrong(app):
    hsm = await _made()
    label = hsm.active_key_id.removeprefix("hsm:")
    with pytest.raises(KeyProviderError, match="no such key"):
        await _hsm("not-there").health()
    with pytest.raises(KeyProviderError, match="no such token"):
        await _hsm(label, token="other").health()
    assert await hsm.health() == "available"


async def test_everything_moves_into_the_hsm_and_back(client, admin, monkeypatch):
    owner, old = await _store("safe"), await _store_as_before("safe too")
    await add_company(client, admin)
    before = key_provider()
    hsm = await _made()
    pin_file = os.path.join(os.path.dirname(os.environ["SOFTHSM2_CONF"]), "pin")
    with open(pin_file, "w") as fh:  # noqa: ASYNC230
        fh.write(PIN + "\n")
    in_hsm = get_settings().model_copy(
        update={
            "master_key": "hsm",
            "hsm_module": MODULE,
            "hsm_token": "pamx",
            "hsm_key": hsm.active_key_id.removeprefix("hsm:"),
            "hsm_pin_file": pin_file,
        }
    )

    async def canary() -> str:
        async with session_factory()() as session:
            return await KekCanaryService(KekCanaryRepository(session), key_provider()).check()

    async def master() -> dict:
        return (await client.get("/keys/master", headers=admin)).json()["data"]

    assert await master() == {"in_hsm": False, "problem": None, "fips": fips.enabled()}
    try:
        # Both: the old key opens what it made until everything is moved.
        set_key_provider(provider_from(in_hsm))
        assert await canary() == "rewrapped"
        assert (await _keys(client, admin))["vault"]["master_waiting"] >= 1
        await rewrap_keys()
        assert all(k["master_waiting"] == 0 for k in (await _keys(client, admin)).values())

        # The HSM alone.
        set_key_provider(provider_from(in_hsm.model_copy(update={"vault_kek": ""})))
        assert await canary() == "ok"
        assert (await _read(owner), await _read(old)) == ("safe", "safe too")
        assert await master() == {"in_hsm": True, "problem": None, "fips": fips.enabled()}
        await client.post("/keys/vault/rotate", headers=admin)
        await _chain_is_whole(client, admin)

        # A node without it does not start.
        set_key_provider(before)
        with pytest.raises(KekMismatch):
            await canary()
    finally:
        set_key_provider(provider_from(in_hsm.model_copy(update={"master_key": "file"})))
        await canary()
        await rewrap_keys()
        set_key_provider(before)
        tenant_key_service.clear_cache()
    assert await _read(owner) == "safe" and await canary() == "ok"
