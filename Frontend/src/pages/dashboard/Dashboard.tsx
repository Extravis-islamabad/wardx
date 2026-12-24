import { ErrorState, PageShell, Text } from '@/components';
import { GlobalSearch } from '@/components/layout/GlobalSearch';
import { PERMISSIONS } from '@/constants/enums/permissions';
import { useAuth } from '@/context/AuthContext';
import {
  ActivityChart,
  AttentionPanel,
  ClusterPanel,
  CoverageCard,
  Globe,
  GrowthChart,
  HighAlertsBanner,
  NextSteps,
  SummaryTiles,
} from '@/features/dashboard/components';
import { useDashboardActivity, useDashboardSummary } from '@/features/dashboard/hooks';
import { RotationAttentionPanel } from '@/features/rotation/components';

/** Home: what to do next on the left, the search in the middle, how things stand around it. */
export default function Dashboard() {
  const { user, canAccess } = useAuth();
  const summary = useDashboardSummary();
  const activity = useDashboardActivity();
  const canSeeAlerts = canAccess({ permission: PERMISSIONS.AUDIT_VIEW });
  const canSeeAttention = canAccess({ permission: [PERMISSIONS.AUDIT_VIEW, PERMISSIONS.SAFES_MANAGE] });
  return (
    <PageShell bare>
      {summary.isError ? <ErrorState error={summary.error} onRetry={() => void summary.refetch()} /> : null}
      {canSeeAlerts && (
        <HighAlertsBanner canAcknowledge={canAccess({ permission: PERMISSIONS.ALERTS_ACKNOWLEDGE })} />
      )}
      {activity.isError ? <ErrorState error={activity.error} onRetry={() => void activity.refetch()} /> : null}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[300px_minmax(0,1fr)] xl:grid-cols-[300px_minmax(0,1fr)_300px]">
        <div className="flex min-w-0 flex-col gap-4">
          <div className="pt-1">
            <Text as="h1" variant="page">
              Security overview
            </Text>
            <Text as="div" variant="body_sm" className="mt-1 text-(--muted-foreground)!">
              Welcome, {user?.full_name || user?.username}
            </Text>
          </div>
          <div className="flex-1">
            <NextSteps data={summary.data} loading={summary.isLoading} />
          </div>
        </div>
        <div className="relative hidden min-h-[430px] min-w-0 flex-col justify-end lg:flex">
          <Globe className="pointer-events-none absolute inset-x-0 top-0 h-[calc(100%-56px)] w-full" />
          <GlobalSearch size="large" className="relative w-full" />
        </div>
        <div className="flex min-w-0 flex-col gap-4 lg:col-span-2 lg:flex-row xl:col-span-1 xl:flex-col [&>*]:flex-1">
          <CoverageCard data={summary.data} loading={summary.isLoading} />
          <GrowthChart data={activity.data} loading={activity.isLoading} />
        </div>
      </div>
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-[440px_minmax(0,1fr)]">
        <SummaryTiles data={summary.data} loading={summary.isLoading} />
        <ActivityChart data={activity.data} loading={activity.isLoading} />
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
