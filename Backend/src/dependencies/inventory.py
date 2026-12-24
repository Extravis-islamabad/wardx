"""Inventory service providers (targets and privileged accounts).

``build_*`` wire a service from a session for callers without a request (the
gateway, scheduler jobs); the ``get_*`` providers use the same wiring.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from src.dependencies.audit import build_audit_service
from src.dependencies.database import SQLSessionDep
from src.dependencies.safes import build_policy_inheritance, build_safe_access_service
from src.dependencies.vault import build_vault_service
from src.repositories.inventory.account_file_repository import AccountFileRepository
from src.repositories.inventory.account_repository import AccountRepository
from src.repositories.inventory.account_shelf_repository import AccountShelfRepository
from src.repositories.inventory.changer_repository import ChangerRepository
from src.repositories.inventory.site_repository import SiteRepository
from src.repositories.inventory.target_repository import TargetRepository
from src.repositories.inventory.template_repository import TemplateRepository
from src.repositories.safes.folder_repository import FolderRepository
from src.repositories.safes.safe_member_repository import SafeMemberRepository
from src.repositories.safes.safe_repository import SafeRepository
from src.services.inventory.account_fields import AccountFields
from src.services.inventory.account_file_service import AccountFileService
from src.services.inventory.account_service import AccountService
from src.services.inventory.account_shelf_service import AccountShelfService
from src.services.inventory.personal_folder_service import PersonalFolderService
from src.services.inventory.target_service import TargetService
from src.services.inventory.template_service import TemplateService


def build_target_service(session: AsyncSession) -> TargetService:
    return TargetService(
        TargetRepository(session),
        AccountRepository(session),
        build_vault_service(session),
        build_audit_service(session),
        build_safe_access_service(session),
        SiteRepository(session),
        ChangerRepository(session),
    )


def build_account_service(session: AsyncSession) -> AccountService:
    return AccountService(
        AccountRepository(session),
        TargetRepository(session),
        build_vault_service(session),
        build_audit_service(session),
        build_safe_access_service(session),
        AccountFields(
            TemplateRepository(session), AccountRepository(session), build_vault_service(session)
        ),
    )


def build_account_file_service(session: AsyncSession) -> AccountFileService:
    return AccountFileService(
        AccountFileRepository(session),
        build_account_service(session),
        build_vault_service(session),
        build_audit_service(session),
    )


async def get_account_file_service(session: SQLSessionDep) -> AccountFileService:
    return build_account_file_service(session)


AccountFileServiceDep = Annotated[AccountFileService, Depends(get_account_file_service)]


def build_personal_folder_service(session: AsyncSession) -> PersonalFolderService:
    return PersonalFolderService(
        SafeRepository(session),
        FolderRepository(session),
        SafeMemberRepository(session),
        TargetRepository(session),
        build_account_service(session),
        build_policy_inheritance(session),
        build_audit_service(session),
    )


async def get_personal_folder_service(session: SQLSessionDep) -> PersonalFolderService:
    return build_personal_folder_service(session)


async def get_target_service(session: SQLSessionDep) -> TargetService:
    return build_target_service(session)


async def get_account_service(session: SQLSessionDep) -> AccountService:
    return build_account_service(session)


async def get_account_shelf_service(session: SQLSessionDep) -> AccountShelfService:
    return AccountShelfService(AccountShelfRepository(session), build_account_service(session))


async def get_template_service(session: SQLSessionDep) -> TemplateService:
    return TemplateService(TemplateRepository(session), build_audit_service(session))


TemplateServiceDep = Annotated[TemplateService, Depends(get_template_service)]
AccountShelfServiceDep = Annotated[AccountShelfService, Depends(get_account_shelf_service)]
PersonalFolderServiceDep = Annotated[PersonalFolderService, Depends(get_personal_folder_service)]
TargetServiceDep = Annotated[TargetService, Depends(get_target_service)]
AccountServiceDep = Annotated[AccountService, Depends(get_account_service)]
