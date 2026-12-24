"""A master key in an HSM beside one from the configuration, while moving from one to the other.

New wraps come from the active one; what the other made still opens.
"""

from __future__ import annotations

from src.keys.file_provider import FileKeyProvider
from src.keys.hsm_provider import PREFIX, HsmKeyProvider
from src.keys.provider import KeyProvider, KeyProviderError, WrappedKey


class CombinedKeyProvider:
    def __init__(
        self, hsm: HsmKeyProvider, file: FileKeyProvider | None, *, hsm_active: bool
    ) -> None:
        self._hsm, self._file = hsm, file
        active = hsm if hsm_active else file
        if active is None:
            raise KeyProviderError("No master key is configured")
        self._active: KeyProvider = active

    @property
    def active_key_id(self) -> str:
        return self._active.active_key_id

    async def wrap(self, key: bytes, aad: bytes) -> WrappedKey:
        return await self._active.wrap(key, aad)

    async def unwrap(self, wrapped: WrappedKey, aad: bytes) -> bytes:
        if wrapped.key_id.startswith(PREFIX):
            return await self._hsm.unwrap(wrapped, aad)
        if self._file is None:
            raise KeyProviderError(f"KEK {wrapped.key_id} is not loaded")
        return await self._file.unwrap(wrapped, aad)

    async def generate(self, aad: bytes) -> tuple[bytes, WrappedKey]:
        return await self._active.generate(aad)

    async def health(self) -> str:
        return await self._active.health()
