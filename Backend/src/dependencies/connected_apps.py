"""Apps a person connected to PAMX."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends

from src.core.config import get_settings
from src.dependencies.audit import build_audit_service
from src.dependencies.database import SQLSessionDep
from src.dependencies.identity import build_auth_service
from src.repositories.identity.connected_app_repository import ConnectedAppRepository
from src.repositories.identity.user_repository import UserRepository
from src.services.identity.connected_app_service import ConnectedAppService


async def get_connected_app_service(session: SQLSessionDep) -> ConnectedAppService:
    return ConnectedAppService(
        ConnectedAppRepository(session),
        UserRepository(session),
        build_auth_service(session),
        build_audit_service(session),
        get_settings().extension_ids,
    )


ConnectedAppServiceDep = Annotated[ConnectedAppService, Depends(get_connected_app_service)]
