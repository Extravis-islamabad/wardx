import { KpiBar, KpiTone, toneIf } from '@/components';
import { ROUTES } from '@/constants/enums/routes';
import { coverageOf } from '@/features/dashboard/coverage';
import type { DashboardSummary } from '@/services/dashboard-services';

/** The dashboard's headline cards, each a link to its list. */
export function SummaryTiles({ data, loading }: { data?: DashboardSummary; loading: boolean }) {
  const { missing } = coverageOf(data);
  return (
    <KpiBar
      perRow={2}
      items={[
        {
          label: 'Credentials',
          value: data?.accounts,
          note: data && (!data.accounts ? 'None yet' : missing ? `${missing} without a password` : 'All passwords stored'),
          loading,
          to: ROUTES.ACCOUNTS,
        },
        {
          label: 'Assets',
          value: data?.targets,
          note: 'Protected systems',
          loading,
          to: ROUTES.TARGETS,
        },
        {
          label: 'In use now',
          value: data?.active_checkouts,
          note: data && `${data.my_active_checkouts} yours`,
          loading,
          to: ROUTES.CHECKOUTS,
        },
        {
          label: 'Waiting for approval',
          value: data?.pending_requests,
          note: data && `${data.my_open_requests} yours open`,
          loading,
          to: ROUTES.REQUESTS,
          tone: toneIf(data?.pending_requests, KpiTone.WARNING),
        },
      ]}
    />
  );
}

export default SummaryTiles;
