"""The key provider the configuration asks for."""

from __future__ import annotations

from src.core.config import Settings, resolve_hsm_pin, resolve_vault_kek
from src.keys.combined_provider import CombinedKeyProvider
from src.keys.file_provider import FileKeyProvider
from src.keys.hsm_provider import HsmKeyProvider, HsmSettings
from src.keys.provider import KeyProvider


def hsm_from(settings: Settings) -> HsmKeyProvider:
    return HsmKeyProvider(
        HsmSettings(
            settings.hsm_module, settings.hsm_token, settings.hsm_key, resolve_hsm_pin(settings)
        )
    )


def provider_from(settings: Settings) -> KeyProvider:
    in_hsm = settings.master_key == "hsm"
    if in_hsm and not settings.hsm_module:
        raise RuntimeError("WARDX_MASTER_KEY=hsm needs WARDX_HSM_MODULE")
    file = None
    if settings.vault_kek or settings.vault_kek_retired or not in_hsm:
        # After the move only older keys may be left: then the first of them stands in.
        retired = settings.vault_kek_retired
        file = FileKeyProvider.from_base64(
            settings.vault_kek
            or (retired.split(",")[0] if in_hsm else resolve_vault_kek(settings)),
            retired,
        )
    if not settings.hsm_module:
        return file
    return CombinedKeyProvider(hsm_from(settings), file, hsm_active=in_hsm)
