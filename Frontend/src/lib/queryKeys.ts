import { authKeys } from '@/features/auth/hooks/authKeys';
import { dashboardKeys } from '@/features/dashboard/hooks/dashboardKeys';
import { inventoryKeys } from '@/features/inventory/hooks/inventoryKeys';
import { accessKeys } from '@/features/access/hooks/accessKeys';
import { sessionsKeys } from '@/features/sessions/hooks/sessionsKeys';
import { auditKeys } from '@/features/audit/hooks/auditKeys';
import { identityKeys } from '@/features/identity/hooks/identityKeys';
import { extraLocksKeys } from '@/features/extra-locks/hooks/extraLocksKeys';
import { discoveryKeys } from '@/features/discovery/hooks/discoveryKeys';
import { reportsKeys } from '@/features/reports/hooks/reportsKeys';
import { eventRulesKeys } from '@/features/event-rules/hooks/eventRulesKeys';
import { mailKeys } from '@/features/mail/hooks/mailKeys';
import { logReceiversKeys } from '@/features/log-forwarding/hooks/logReceiversKeys';
import { ticketSystemsKeys } from '@/features/ticket-systems/hooks/ticketSystemsKeys';
import { safesKeys } from '@/features/safes/hooks/safesKeys';
import { notifyKeys } from '@/features/notify/hooks/notifyKeys';
import { providerKeys } from '@/features/provider/hooks/providerKeys';

export {
  authKeys,
  dashboardKeys,
  inventoryKeys,
  accessKeys,
  sessionsKeys,
  auditKeys,
  identityKeys,
  discoveryKeys,
  reportsKeys,
  eventRulesKeys,
  logReceiversKeys,
  mailKeys,
  ticketSystemsKeys,
  safesKeys,
  notifyKeys,
  providerKeys,
};

/**
 * Namespaced facade for ergonomic call sites:
 *   queryKeys.inventory.targets(params)
 *   queryKeys.auth.mfa()
 */
export const queryKeys = {
  auth: authKeys,
  dashboard: dashboardKeys,
  inventory: inventoryKeys,
  access: accessKeys,
  sessions: sessionsKeys,
  audit: auditKeys,
  identity: identityKeys,
  discovery: discoveryKeys,
  extraLocks: extraLocksKeys,
  safes: safesKeys,
  notify: notifyKeys,
  provider: providerKeys,
};
