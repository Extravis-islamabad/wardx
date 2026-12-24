"""What may cross between a folder's remote desktops and people's own computers.

``desktop_transfers``: any of paste, copy, upload and download; none by default. Who may read
and change it is as for application access. The gateway enforces it (src/gateway/transfers.py).
"""

from __future__ import annotations

import uuid

from src.contracts.dto.safes.safe_dto import SafeDTO
from src.services.safes.safe_app_fetch_service import SafeAppFetchService


class SafeDesktopService(SafeAppFetchService):
    _action = "safe.desktop_update"

    @staticmethod
    def _view(safe: SafeDTO) -> dict:
        return {"desktop_transfers": list(safe.desktop_transfers)}

    async def allowed(self, safe_id: uuid.UUID) -> frozenset[str]:
        safe = await self._safes.get(safe_id)
        return frozenset(safe.desktop_transfers) if safe else frozenset()
