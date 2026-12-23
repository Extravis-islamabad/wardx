import type { DashboardSummary } from '@/services/dashboard-services';

/** How many accounts have their password stored. Never rounds up to 100% while one is missing. */
export function coverageOf(data: DashboardSummary | undefined) {
  const total = data?.accounts ?? 0;
  const missing = data?.accounts_without_secret ?? 0;
  const stored = total - missing;
  return { total, missing, stored, percent: total ? Math.floor((stored / total) * 100) : null };
}
