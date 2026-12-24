"""Who is acting: carried from the authenticated request into services and the audit trail."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING

from src.core.enums import Role
from src.core.tenant import current_tenant

if TYPE_CHECKING:
    from src.contracts.dto.identity.user_dto import UserDTO


@dataclass(frozen=True)
class SignIn:
    """What an identity provider settled about a sign-in, and which app it is for; empty for
    PAMX's own in the console."""

    # The provider asked for a second factor, so PAMX does not.
    mfa_proven: bool = False
    # Then the provider has to be asked again, however busy the person is.
    ends: datetime | None = None
    # Set for a connected app's tokens (core/app_scope.py), not for the console's.
    app_id: uuid.UUID | None = None
    app_kind: str | None = None


@dataclass(frozen=True)
class Actor:
    id: uuid.UUID | None
    username: str
    role: Role
    source_ip: str | None = None
    # Direct per-user grants (iam.user_permissions), on top of the role's permissions.
    grants: frozenset[str] = frozenset()
    # A custom role's permissions, in place of the built-in role's bundle.
    custom: frozenset[str] | None = None
    role_requires_mfa: bool = False
    sign_in: SignIn = SignIn()
    # Belongs to the default company, which runs the installation.
    platform: bool = field(default_factory=lambda: current_tenant().is_default)

    @classmethod
    def of(
        cls, user: UserDTO, source_ip: str | None = None, grants: frozenset[str] = frozenset()
    ) -> Actor:
        return cls(
            id=user.id,
            username=user.username,
            role=Role(user.role),
            source_ip=source_ip,
            grants=grants,
            custom=user.role_permissions if user.custom_role_id else None,
            role_requires_mfa=user.role_requires_mfa,
            sign_in=user.sign_in,
        )

    @property
    def permissions(self) -> frozenset[str]:
        """Everything the actor may do: their role's permissions plus their direct grants
        (never a codename only application identities hold, nor, outside the default
        company, one about the installation)."""
        from src.core.permissions import APP_ONLY, PLATFORM_ONLY, role_permissions

        held = self.custom if self.custom is not None else role_permissions(self.role)
        return (held | self.grants) - (APP_ONLY if self.platform else APP_ONLY | PLATFORM_ONLY)

    def can(self, codename: str) -> bool:
        """Whether the actor holds a permission codename (see src/core/permissions.py)."""
        return codename in self.permissions


# Background jobs act as the system: no user id, audited under this name.
SYSTEM_ACTOR = Actor(id=None, username="system", role=Role.ADMIN)
