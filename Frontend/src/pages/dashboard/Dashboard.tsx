import { ErrorState, PageShell } from '@/components';
import { PERMISSIONS } from '@/constants/enums/permissions';
import { useAuth } from '@/context/AuthContext';
import {
  ActivityChart,
  AttentionPanel,
  ClusterPanel,
  CoverageCard,
  GrowthChart,
  HighAlertsBanner,
  SummaryTiles,
} from '@/features/dashboard/components';
import { useDashboardActivity, useDashboardSummary } from '@/features/dashboard/hooks';
import { RotationAttentionPanel } from '@/features/rotation/components';

export default function Dashboard() {
  const { user, canAccess } = useAuth();
  const summary = useDashboardSummary();
  const activity = useDashboardActivity();
  const canSeeAlerts = canAccess({ permission: PERMISSIONS.AUDIT_VIEW });
  const canSeeAttention = canAccess({ permission: [PERMISSIONS.AUDIT_VIEW, PERMISSIONS.SAFES_MANAGE] });
  return (
    <PageShell
      bare
      title="Overview"
      description={`Signed in as ${user?.full_name || user?.username || ''}`}
      kpis={<SummaryTiles data={summary.data} loading={summary.isLoading} />}
    >
      {summary.isError ? <ErrorState error={summary.error} onRetry={() => void summary.refetch()} /> : null}
      {canSeeAlerts && (
        <HighAlertsBanner canAcknowledge={canAccess({ permission: PERMISSIONS.ALERTS_ACKNOWLEDGE })} />
      )}
      {activity.isError ? <ErrorState error={activity.error} onRetry={() => void activity.refetch()} /> : null}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1fr)_300px]">
        <div className="flex min-w-0 flex-col gap-4">
          <ActivityChart data={activity.data} loading={activity.isLoading} />
          <GrowthChart data={activity.data} loading={activity.isLoading} />
        </div>
        <CoverageCard data={summary.data} loading={summary.isLoading} />
      </div>
      {/* Panels side by side on wide screens; each hides itself when there is nothing to show. */}
      <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-2">
        {canSeeAttention && <AttentionPanel />}
        {canAccess({ permission: PERMISSIONS.INVENTORY_VIEW }) && <RotationAttentionPanel />}
        {canAccess({ permission: PERMISSIONS.CLUSTER_VIEW }) && <ClusterPanel />}
      </div>
    </PageShell>
  );
}
