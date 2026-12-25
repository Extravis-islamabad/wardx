"""API v1 routers, aggregated into ``api_router`` (mounted at /api/v1 by the app factory)."""

from fastapi import APIRouter

from src.routers.v1.access import checkouts, emergency, requests, ticket_systems
from src.routers.v1.audit import audit_events
from src.routers.v1.dashboard import dashboard
from src.routers.v1.directory import directory
from src.routers.v1.discovery import discovery
from src.routers.v1.health import health
from src.routers.v1.identity import (
    auth,
    connected_apps,
    mfa,
    roles,
    second_step,
    security_keys,
    sign_in_networks,
    sso,
    sso_providers,
    users,
)
from src.routers.v1.inventory import account_files, accounts, personal, sites, targets, templates
from src.routers.v1.keys import keys
from src.routers.v1.notify import event_rules, log_receivers, mail, notifications, push
from src.routers.v1.platform import tenants
from src.routers.v1.provider import apps, credentials, token
from src.routers.v1.reports import custom_reports, reports
from src.routers.v1.rotation import account_rotation, changers, dependencies, jobs, safe_policy
from src.routers.v1.safes import app_fetch, desktop, members, policy, safes
from src.routers.v1.safes import audit as safe_audit
from src.routers.v1.security import alerts
from src.routers.v1.sessions import command_rules, gateway, live, sessions, tls_cert
from src.routers.v1.vault import extra_locks

api_router = APIRouter()

for _module in (
    health,
    auth,
    mfa,
    security_keys,
    second_step,
    users,
    roles,
    sign_in_networks,
    sso,
    sso_providers,
    connected_apps,
    tenants,
    keys,
    targets,
    sites,
    templates,
    accounts,
    account_files,
    personal,
    extra_locks,
    discovery,
    account_rotation,
    changers,
    dependencies,
    jobs,
    safe_policy,
    safes,
    members,
    policy,
    safe_audit,
    app_fetch,
    desktop,
    apps,
    token,
    credentials,
    notifications,
    event_rules,
    log_receivers,
    mail,
    push,
    requests,
    ticket_systems,
    checkouts,
    emergency,
    alerts,
    audit_events,
    custom_reports,
    reports,
    dashboard,
    gateway,
    tls_cert,
    sessions,
    live,
    command_rules,
    directory,
):
    api_router.include_router(_module.router)
