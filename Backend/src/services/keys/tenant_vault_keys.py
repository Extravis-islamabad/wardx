"""The key provider of a company's vault: data keys wrapped under the company's own key.

Same interface as the master-key provider (src/keys/provider.py), so the vault does not
know the difference. The company's vault key is itself wrapped by the master key and kept
in the main database, and every wrap is bound to the company's id: a secret copied into
another company's database cannot be opened there.

Before there were several companies, the default one wrapped its data keys with the master key
directly. Those still open here (``before``); the re-wrap job (key_rotation_service.py) moves
them to the company's key.
"""

from __future__ import annotations

import uuid

from src.core.enums import KeyPurpose
from src.keys.provider import KeyIntegrityError, KeyProvider, KeyProviderError, WrappedKey
from src.services.keys.tenant_key_service import TenantKeyService
from src.vault.envelope import (
    VaultIntegrityError,
    new_data_key,
    unwrap_data_key,
    wrap_data_key,
)

_PREFIX = "tenant-vault-v"


def vault_key_id(version: int) -> str:
    """What vault.secrets.kek_id says for a data key wrapped by this version."""
    return f"{_PREFIX}{version}"


class TenantVaultKeys:
    active_key_id = "tenant-vault"

    def __init__(
        self, keys: TenantKeyService, tenant_id: uuid.UUID, before: KeyProvider | None = None
    ) -> None:
        self._before = before
        self._tenant_keys = keys
        self._bound = f"tenant:{tenant_id}|".encode()

    async def wrap(self, key: bytes, aad: bytes) -> WrappedKey:
        version, tenant_key = await self._tenant_keys.active(KeyPurpose.VAULT)
        nonce, blob = wrap_data_key(tenant_key, key, self._bound + aad)
        return WrappedKey(vault_key_id(version), nonce, blob)

    async def unwrap(self, wrapped: WrappedKey, aad: bytes) -> bytes:
        version = wrapped.key_id.removeprefix(_PREFIX)
        if version == wrapped.key_id and self._before is not None:
            return await self._before.unwrap(wrapped, aad)
        if version == wrapped.key_id or not version.isdigit():
            raise KeyProviderError("This secret was not sealed for this company")
        tenant_key = await self._tenant_keys.version(KeyPurpose.VAULT, int(version))
        if tenant_key is None:
            raise KeyProviderError(f"The company's vault key {version} is missing")
        try:
            return unwrap_data_key(tenant_key, wrapped.nonce, wrapped.blob, self._bound + aad)
        except VaultIntegrityError as exc:
            raise KeyIntegrityError(str(exc)) from exc

    async def generate(self, aad: bytes) -> tuple[bytes, WrappedKey]:
        key = new_data_key()
        return key, await self.wrap(key, aad)

    async def health(self) -> str:
        await self._tenant_keys.active(KeyPurpose.VAULT)
        return "available"
