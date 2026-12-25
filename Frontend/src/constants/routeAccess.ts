import { ROUTES } from './enums/routes';
import { MODULES, PERMISSIONS } from './enums/modules';

export type RouteAccessConfig = {
  /** Required module code(s). Not enforced until the backend issues modules. */
  module?: string | string[];
  /** Required permission codename(s) — any one of them passes. */
  permission?: string | string[];
};

/**
 * Single source of truth for route gates: the router, the nav and in-page links all read it.
 * An entry without a permission is open to every signed-in user.
 */
export const ROUTE_ACCESS: Partial<Record<string, RouteAccessConfig>> = {
  [ROUTES.HOME]: { module: MODULES.DASHBOARD, permission: PERMISSIONS.DASHBOARD_VIEW },

  [ROUTES.TARGETS]: { module: MODULES.INVENTORY, permission: PERMISSIONS.INVENTORY_VIEW },
  [ROUTES.ACCOUNTS]: { module: MODULES.INVENTORY, permission: PERMISSIONS.INVENTORY_VIEW },
  [ROUTES.ACCOUNT_DETAIL]: { module: MODULES.INVENTORY, permission: PERMISSIONS.INVENTORY_VIEW },
  [ROUTES.SAFES]: { module: MODULES.INVENTORY, permission: PERMISSIONS.INVENTORY_VIEW },
  [ROUTES.TEMPLATES]: { module: MODULES.INVENTORY, permission: PERMISSIONS.TEMPLATES_MANAGE },
  [ROUTES.EXTRA_LOCKS]: { module: MODULES.INVENTORY, permission: PERMISSIONS.ACCOUNTS_MANAGE },
  [ROUTES.SITES]: { module: MODULES.INVENTORY, permission: PERMISSIONS.TARGETS_MANAGE },
  [ROUTES.DISCOVERY]: { module: MODULES.INVENTORY, permission: PERMISSIONS.TARGETS_MANAGE },
  [ROUTES.CHANGERS]: { module: MODULES.INVENTORY, permission: PERMISSIONS.CHANGERS_MANAGE },
  [ROUTES.ROTATION]: { module: MODULES.INVENTORY, permission: PERMISSIONS.INVENTORY_VIEW },

  [ROUTES.REQUESTS]: { module: MODULES.ACCESS, permission: [PERMISSIONS.ACCESS_USE, PERMISSIONS.CHECKOUTS_VIEW_ALL] },
  [ROUTES.CHECKOUTS]: { module: MODULES.ACCESS, permission: [PERMISSIONS.ACCESS_USE, PERMISSIONS.CHECKOUTS_VIEW_ALL] },

  [ROUTES.SESSIONS]: { module: MODULES.SESSIONS, permission: [PERMISSIONS.ACCESS_USE, PERMISSIONS.SESSIONS_VIEW_ALL] },
  [ROUTES.DESKTOP]: { module: MODULES.SESSIONS, permission: PERMISSIONS.ACCESS_USE },
  [ROUTES.COMMAND_POLICY]: {
    module: MODULES.SESSIONS,
    permission: PERMISSIONS.COMMAND_POLICY_VIEW,
  },

  [ROUTES.AUDIT]: { module: MODULES.AUDIT, permission: PERMISSIONS.AUDIT_VIEW },
  // The API wants audit.view as well; whoever sets policy normally has it.
  [ROUTES.EVENT_RULES]: { module: MODULES.AUDIT, permission: PERMISSIONS.COMMAND_POLICY_MANAGE },
  [ROUTES.MAIL]: { module: MODULES.AUDIT, permission: PERMISSIONS.COMMAND_POLICY_MANAGE },
  [ROUTES.LOG_FORWARDING]: { module: MODULES.AUDIT, permission: PERMISSIONS.COMMAND_POLICY_MANAGE },
  [ROUTES.TICKET_SYSTEMS]: { module: MODULES.ACCESS, permission: PERMISSIONS.COMMAND_POLICY_MANAGE },
  [ROUTES.REPORTS]: { module: MODULES.AUDIT, permission: PERMISSIONS.AUDIT_VIEW },
  [ROUTES.REPORT_BUILDER]: { module: MODULES.AUDIT, permission: PERMISSIONS.AUDIT_VIEW },

  [ROUTES.USERS]: { module: MODULES.IDENTITY, permission: PERMISSIONS.USERS_MANAGE },
  [ROUTES.ROLES]: { module: MODULES.IDENTITY, permission: PERMISSIONS.ROLES_MANAGE },
  [ROUTES.NETWORKS]: { module: MODULES.IDENTITY, permission: PERMISSIONS.ROLES_MANAGE },
  [ROUTES.DIRECTORY]: { module: MODULES.IDENTITY, permission: PERMISSIONS.DIRECTORY_MANAGE },
  [ROUTES.SSO]: { module: MODULES.IDENTITY, permission: PERMISSIONS.DIRECTORY_MANAGE },
  [ROUTES.SECOND_STEP]: { module: MODULES.IDENTITY, permission: PERMISSIONS.DIRECTORY_MANAGE },
  [ROUTES.APPS]: { module: MODULES.IDENTITY, permission: PERMISSIONS.APPS_MANAGE },

  [ROUTES.KEYS]: { module: MODULES.IDENTITY, permission: PERMISSIONS.KEYS_MANAGE },
  [ROUTES.COMPANIES]: { module: MODULES.PLATFORM, permission: PERMISSIONS.TENANTS_MANAGE },

  // Every signed-in user must reach their own MFA settings, including mid-enrolment.
  [ROUTES.SECURITY]: {},
};

/** The gate for a route; an unlisted route is open to every signed-in user. */
export const routeAccessOf = (route: string): RouteAccessConfig => ROUTE_ACCESS[route] ?? {};
