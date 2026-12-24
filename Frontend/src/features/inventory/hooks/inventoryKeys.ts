import type { PageQuery } from '@/types/api';

/** Inventory (targets + accounts) query-key factory. Re-exported via src/lib/queryKeys.ts. */
export const inventoryKeys = {
  all: ['inventory'] as const,
  targetsAll: () => ['inventory', 'targets'] as const,
  targets: (params: PageQuery) => ['inventory', 'targets', params] as const,
  sites: () => ['inventory', 'sites'] as const,
  changers: () => ['inventory', 'changers'] as const,
  templates: () => ['inventory', 'templates'] as const,
  accountsAll: () => ['inventory', 'accounts'] as const,
  /** Under accountsAll, so account changes refresh an open account page too. */
  account: (id: string) => ['inventory', 'accounts', 'one', id] as const,
  accountFiles: (id: string) => ['inventory', 'account-files', id] as const,
  accounts: (params: PageQuery) => ['inventory', 'accounts', params] as const,
};
