"""Folder tree DTOs: a folder is a safe with a place in the tree."""

from __future__ import annotations

import uuid
from dataclasses import dataclass


@dataclass(frozen=True)
class FolderDTO:
    id: uuid.UUID
    name: str
    parent_id: uuid.UUID | None
    inherit_permissions: bool
    # The folder whose members apply here: itself unless it inherits.
    permission_source_id: uuid.UUID
    is_active: bool
    account_count: int = 0
    inherit_policy: bool = False

    def location_view(self) -> dict:
        return {
            "parent_id": str(self.parent_id) if self.parent_id else None,
            "inherit_permissions": self.inherit_permissions,
            "permission_source_id": str(self.permission_source_id),
            "inherit_policy": self.inherit_policy,
        }
