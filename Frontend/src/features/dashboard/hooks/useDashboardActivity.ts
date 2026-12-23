import { useQuery } from '@tanstack/react-query';
import { dashboardService } from '@/services/dashboard-services';
import { dashboardKeys } from './dashboardKeys';

const ACTIVITY_POLL_MS = 5 * 60_000;

/** Weekly use and monthly account counts, for the charts. */
export function useDashboardActivity() {
  return useQuery({
    queryKey: dashboardKeys.activity(),
    queryFn: async () => (await dashboardService.activity()).data,
    refetchInterval: ACTIVITY_POLL_MS,
  });
}
