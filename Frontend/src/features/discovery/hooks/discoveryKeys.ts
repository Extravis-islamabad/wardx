import type { PageQuery } from '@/types/api';

/** Discovery query-key factory. Re-exported via src/lib/queryKeys.ts. */
export const discoveryKeys = {
  all: ['discovery'] as const,
  sources: () => ['discovery', 'sources'] as const,
  findings: (params: PageQuery) => ['discovery', 'findings', params] as const,
  rules: () => ['discovery', 'rules'] as const,
};
