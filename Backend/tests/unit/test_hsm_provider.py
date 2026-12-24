"""How the HSM provider behaves when the module does not: a stand-in for the C library."""

from __future__ import annotations

import pkcs11
import pytest

from src.core.config import Settings
from src.keys.file_provider import FileKeyProvider
from src.keys.hsm_provider import HsmKeyProvider, HsmSettings
from src.keys.load import provider_from
from src.keys.provider import KeyIntegrityError, KeyProviderError, WrappedKey

SETTINGS = HsmSettings("lib", "token", "key", "pin")


class _Key(dict):
    def __init__(self, module: _Module) -> None:
        super().__init__({pkcs11.Attribute.EXTRACTABLE: False})
        self._module = module

    def decrypt(self, blob: bytes, **_: object) -> bytes:
        if self._module.broken:
            self._module.broken -= 1
            raise pkcs11.SessionHandleInvalid
        return blob[:-16]


class _Module:
    """Library, token and session in one."""

    def __init__(self, broken: int = 0, pin: str = "pin") -> None:
        self.broken, self.pin, self.logins = broken, pin, 0

    def get_token(self, token_label: str) -> _Module:
        return self

    def open(self, user_pin: str, rw: bool) -> _Module:
        self.logins += 1
        if user_pin != self.pin:
            raise pkcs11.PinIncorrect
        return self

    def get_key(self, **_: object) -> _Key:
        return _Key(self)

    def close(self) -> None: ...

    def reinitialize(self) -> None: ...


def _with(monkeypatch, module: _Module) -> HsmKeyProvider:
    monkeypatch.setattr(pkcs11, "lib", lambda _: module)
    return HsmKeyProvider(SETTINGS)


WRAPPED = WrappedKey("hsm:key", b"n" * 12, b"k" * 32 + b"t" * 16)


async def test_a_lost_login_is_renewed_once(monkeypatch):
    module = _Module(broken=1)
    assert await _with(monkeypatch, module).unwrap(WRAPPED, b"") == b"k" * 32
    assert module.logins == 2
    module = _Module(broken=9)
    with pytest.raises(KeyProviderError, match="SessionHandleInvalid"):
        await _with(monkeypatch, module).unwrap(WRAPPED, b"")
    assert module.logins == 2


async def test_a_wrong_pin_is_tried_once_only(monkeypatch):
    module = _Module(pin="another")
    hsm = _with(monkeypatch, module)
    for _ in range(4):
        with pytest.raises(KeyProviderError, match="PIN"):
            await hsm.health()
    assert module.logins == 1


def test_settings_decide_the_provider():
    kek = "MDEyMzQ1Njc4OTAxMjM0NTY3ODkwMTIzNDU2Nzg5MDE="  # gitleaks:allow
    hsm = {"hsm_module": "lib", "hsm_token": "t", "hsm_key": "k", "hsm_pin": "p"}

    def of(**given: str):
        return provider_from(Settings(_env_file=None, environment="production", **given))

    assert isinstance(of(vault_kek=kek), FileKeyProvider)
    # The HSM's settings alone do not switch to it.
    assert not of(vault_kek=kek, **hsm).active_key_id.startswith("hsm:")
    for keys in ({}, {"vault_kek": kek}, {"vault_kek": "", "vault_kek_retired": kek}):
        assert of(**{"vault_kek": "", **keys}, master_key="hsm", **hsm).active_key_id == "hsm:k"
    with pytest.raises(RuntimeError, match="WARDX_HSM_MODULE"):
        of(master_key="hsm")
    with pytest.raises(KeyProviderError, match="WARDX_HSM_TOKEN"):
        of(master_key="hsm", hsm_module="lib")
    with pytest.raises(RuntimeError, match="WARDX_VAULT_KEK"):
        of(vault_kek="")


async def test_altered_data_is_told_from_a_broken_module(monkeypatch):
    module = _Module()
    hsm = _with(monkeypatch, module)

    def decrypt(self: _Key, blob: bytes, **_: object) -> bytes:
        if blob == WRAPPED.blob or module.broken:
            raise pkcs11.GeneralError
        return blob

    monkeypatch.setattr(_Key, "decrypt", decrypt)
    monkeypatch.setattr(_Key, "encrypt", lambda _, data, **__: data, raising=False)
    with pytest.raises(KeyIntegrityError):
        await hsm.unwrap(WRAPPED, b"")
    module.broken = 9
    with pytest.raises(KeyProviderError):
        await hsm.unwrap(WRAPPED, b"")
