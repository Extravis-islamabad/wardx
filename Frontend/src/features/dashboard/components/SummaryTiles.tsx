import { KpiBar, KpiTone, toneIf } from '@/components';
import { ROUTES } from '@/constants/enums/routes';
import { coverageOf } from '@/features/dashboard/coverage';
import type { DashboardSummary } from '@/services/dashboard-services';

const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`;

/** The dashboard's headline cards, each a link to its list. */
export function SummaryTiles({ data, loading }: { data?: DashboardSummary; loading: boolean }) {
  const { missing, percent } = coverageOf(data);
  return (
    <KpiBar
      items={[
        {
          label: 'Password coverage',
          value: percent === null ? null : `${percent}%`,
          note: data && (missing ? `${plural(missing, 'account')} without one` : 'Nothing missing'),
          loading,
          to: ROUTES.ACCOUNTS,
        },
        {
          label: 'Privileged accounts',
          value: data?.accounts,
          note: data && `On ${plural(data.targets, 'target')}`,
          loading,
          to: ROUTES.ACCOUNTS,
        },
        {
          label: 'Active check-outs',
          value: data?.active_checkouts,
          note: data && `${data.my_active_checkouts} yours`,
          loading,
          to: ROUTES.CHECKOUTS,
        },
        {
          label: 'Pending approvals',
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
