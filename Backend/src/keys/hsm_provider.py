"""Key provider backed by an AES-256 key inside a hardware security module (PKCS#11).

The key never leaves the module: wrapping and unwrapping happen inside, with AES-GCM. A wrapped
key names the module's key by its label, so replacing the key is making one with another label;
older ones stay in the module for what is still under them.

PKCS#11 is a C library that blocks and is not safe to use from several threads, so everything
goes through one thread of its own, on one login. Lost logins (the module restarted, the network
was away) are renewed once per call.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any

import structlog

from src.keys.provider import KeyIntegrityError, KeyProviderError, WrappedKey

logger = structlog.get_logger(__name__)

PREFIX = "hsm:"
LABEL_MAX = 60  # with the prefix it has to fit the kek_id columns
_NONCE_BYTES = 12
_KEY_BYTES = 32
_WAIT_SECONDS = 20
_HEALTH_WAIT_SECONDS = 3  # what asks for it gives up after five


@dataclass(frozen=True)
class HsmSettings:
    module: str  # the vendor's library
    token: str
    key: str
    pin: str


class HsmKeyProvider:
    def __init__(self, settings: HsmSettings) -> None:
        if not (settings.token and settings.key and settings.pin):
            raise KeyProviderError(
                "The HSM needs WARDX_HSM_TOKEN, WARDX_HSM_KEY and WARDX_HSM_PIN or _PIN_FILE"
            )
        if len(settings.key) > LABEL_MAX:
            raise KeyProviderError(f"The label of an HSM key has at most {LABEL_MAX} characters")
        self._settings = settings
        self._thread = ThreadPoolExecutor(1, "hsm")
        self._session: Any = None
        self._found: dict[str, Any] = {}
        self._pin_refused = ""

    @property
    def active_key_id(self) -> str:
        return PREFIX + self._settings.key

    @property
    def token(self) -> str:
        return self._settings.token

    # ── In the thread ──

    def _open(self, *, writing: bool = False) -> Any:
        import pkcs11

        library = pkcs11.lib(self._settings.module)
        if self._session is None:
            token = library.get_token(token_label=self._settings.token)
            self._session = token.open(user_pin=self._settings.pin, rw=writing)
        return self._session

    def _close(self) -> None:
        import pkcs11

        session, self._session, self._found = self._session, None, {}
        try:
            if session is not None:
                session.close()
            # The library looks for its modules when it starts: one that was away is only
            # found again this way.
            pkcs11.lib(self._settings.module).reinitialize()
        except Exception as exc:
            logger.warning("hsm_close_failed", error=type(exc).__name__)

    def _key(self, label: str) -> Any:
        import pkcs11

        if label not in self._found:
            key = self._open().get_key(
                object_class=pkcs11.ObjectClass.SECRET_KEY,
                key_type=pkcs11.KeyType.AES,
                label=label,
            )
            try:
                if key[pkcs11.Attribute.EXTRACTABLE]:
                    logger.warning("hsm_key_can_leave_the_module", key=label)
            except (pkcs11.AttributeTypeInvalid, pkcs11.AttributeSensitive):
                pass  # not every module says
            self._found[label] = key
        return self._found[label]

    def _decrypt(self, label: str, blob: bytes, given: dict[str, Any]) -> bytes:
        """Modules differ in what they say of altered data; SoftHSM2 calls it a general error.
        If the key can do something else right then, it was the data."""
        import pkcs11

        key = self._key(label)
        try:
            return key.decrypt(blob, **given)
        except (pkcs11.GeneralError, pkcs11.FunctionFailed, pkcs11.DataInvalid) as exc:
            try:
                probe = self._with(os.urandom(_NONCE_BYTES), b"probe")
                sound = bytes(key.decrypt(key.encrypt(b"probe", **probe), **probe)) == b"probe"
            except pkcs11.PKCS11Error:
                sound = False
            if sound:
                raise KeyIntegrityError("wrapped key failed authentication") from exc
            raise

    def _run(self, work: Callable[[], Any]) -> Any:
        """``work``, once more on a new login if the first one was lost."""
        import pkcs11

        refused = (
            pkcs11.NoSuchKey,
            pkcs11.MultipleObjectsReturned,
            pkcs11.MechanismInvalid,
        )
        if self._pin_refused:
            raise KeyProviderError(self._pin_refused)
        for last in (False, True):
            try:
                return work()
            except (pkcs11.PinIncorrect, pkcs11.PinLocked, pkcs11.PinExpired) as exc:
                # Not tried again until a restart: a module locks itself after a few.
                self._pin_refused = _said(exc)
                raise KeyProviderError(self._pin_refused) from exc
            except refused as exc:
                raise KeyProviderError(_said(exc)) from exc
            except (pkcs11.EncryptedDataInvalid, pkcs11.EncryptedDataLenRange) as exc:
                raise KeyIntegrityError("wrapped key failed authentication") from exc
            except (pkcs11.PKCS11Error, RuntimeError, OSError) as exc:
                self._close()
                if last:
                    raise KeyProviderError(_said(exc)) from exc
        raise AssertionError  # pragma: no cover

    async def _call(self, work: Callable[[], Any], wait: float = _WAIT_SECONDS) -> Any:
        waiting = asyncio.get_running_loop().run_in_executor(self._thread, self._run, work)
        try:
            return await asyncio.wait_for(waiting, wait)
        except TimeoutError as exc:
            raise KeyProviderError("The HSM did not answer in time") from exc

    @staticmethod
    def _with(nonce: bytes, aad: bytes) -> dict[str, Any]:
        import pkcs11

        return {
            "mechanism": pkcs11.Mechanism.AES_GCM,
            "mechanism_param": pkcs11.GCMParams(nonce, aad, 128),
        }

    # ── KeyProvider ──

    async def wrap(self, key: bytes, aad: bytes) -> WrappedKey:
        nonce = os.urandom(_NONCE_BYTES)
        label = self._settings.key
        blob = await self._call(lambda: self._key(label).encrypt(key, **self._with(nonce, aad)))
        return WrappedKey(self.active_key_id, nonce, bytes(blob))

    async def unwrap(self, wrapped: WrappedKey, aad: bytes) -> bytes:
        label = wrapped.key_id.removeprefix(PREFIX)
        given = self._with(wrapped.nonce, aad)
        key = await self._call(lambda: self._decrypt(label, wrapped.blob, given))
        if len(wrapped.blob) != len(key) + 16:
            raise KeyIntegrityError("wrapped key failed authentication")
        return bytes(key)

    async def generate(self, aad: bytes) -> tuple[bytes, WrappedKey]:
        """The key comes from the module's own random numbers."""
        key = bytes(await self._call(lambda: self._open().generate_random(_KEY_BYTES * 8)))
        if len(key) != _KEY_BYTES:
            raise KeyProviderError("The HSM returned a key of the wrong length")
        return key, await self.wrap(key, aad)

    async def health(self) -> str:
        """Asks the module, without what is remembered of it."""

        def ask() -> None:
            self._found.pop(self._settings.key, None)
            self._key(self._settings.key)

        await self._call(ask, _HEALTH_WAIT_SECONDS)
        return "available"

    # ── Setting it up (``wardx hsm``) ──

    async def create_key(self) -> None:
        """The master key, in the module and never to leave it."""
        import pkcs11

        def create() -> None:
            self._close()
            session = self._open(writing=True)
            label = self._settings.key
            if list(session.get_objects({pkcs11.Attribute.LABEL: label})):
                raise KeyProviderError(f"There is a key '{label}' in this HSM already")
            session.generate_key(
                pkcs11.KeyType.AES,
                _KEY_BYTES * 8,
                label=label,
                store=True,
                capabilities=pkcs11.MechanismFlag.ENCRYPT | pkcs11.MechanismFlag.DECRYPT,
                template={
                    pkcs11.Attribute.SENSITIVE: True,
                    pkcs11.Attribute.EXTRACTABLE: False,
                },
            )
            self._close()

        await self._call(create)


def _said(exc: Exception) -> str:
    known = {
        "NoSuchKey": "The HSM has no such key",
        "NoSuchToken": "The HSM has no such token, or is not connected",
        "MultipleObjectsReturned": "The HSM has several keys with this label",
        "PinIncorrect": "The HSM did not accept the PIN",
        "PinLocked": "The HSM has locked the PIN",
        "MechanismInvalid": "The HSM does not do AES-GCM",
    }
    name = type(exc).__name__
    return known.get(name) or f"The HSM could not be used ({name}{f': {exc}' if str(exc) else ''})"
