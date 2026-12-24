import type { PageQuery } from '@/types/api';

/** Reports query-key factory. Re-exported via src/lib/queryKeys.ts. */
export const reportsKeys = {
  all: ['reports'] as const,
  schedules: () => ['reports', 'schedules'] as const,
  files: (params: PageQuery) => ['reports', 'files', params] as const,
  datasets: () => ['reports', 'datasets'] as const,
  custom: () => ['reports', 'custom'] as const,
  readers: () => ['reports', 'readers'] as const,
};
