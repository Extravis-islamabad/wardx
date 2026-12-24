import { PlusOutlined } from '@ant-design/icons';
import { Space, Switch, Tooltip, Typography, type TableProps } from 'antd';
import { useState } from 'react';
import { Button, ConfirmModal, DataTable, ErrorState, StatusTag, Text } from '@/components';
import { StatusVariant } from '@/constants/enums/status';
import { USE_LABEL } from '@/features/rotation/constants';
import { useChangeDependencies, useDependencies } from '@/features/rotation/hooks';
import type { Account } from '@/services/inventory-services';
import type { Dependency, DependencyStatus } from '@/services/rotation-services';
import { fmtTime, fromNow } from '@/utils/format';
import { AddDependenciesModal } from './AddDependenciesModal';

const STATUS: Record<DependencyStatus, { label: string; variant: StatusVariant }> = {
  up_to_date: { label: 'up to date', variant: StatusVariant.SUCCESS },
  waiting: { label: 'waiting for the new password', variant: StatusVariant.WARNING },
  failed: { label: 'failed', variant: StatusVariant.DANGER },
};

/** Services, tasks and pools that run as the account and get its new password. */
export function DependenciesTab({ account, canManage }: { account: Account; canManage: boolean }) {
  const query = useDependencies(account.id);
  const { setRestart, updateNow, remove } = useChangeDependencies(account.id);
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<Dependency | null>(null);
  if (query.isError) return <ErrorState error={query.error} onRetry={() => void query.refetch()} />;

  const columns: TableProps<Dependency>['columns'] = [
    {
      title: 'Runs as this account',
      key: 'name',
      render: (_, d) => (
        <>
          <Typography.Text strong>{d.name}</Typography.Text>
          <Typography.Text type="secondary" className="block text-xs">
            {USE_LABEL[d.kind]} on {d.target_name}
          </Typography.Text>
        </>
      ),
    },
    {
      title: 'Password',
      key: 'status',
      render: (_, d) => (
        <>
          <StatusTag {...STATUS[d.status]} />
          {d.detail && d.status !== 'up_to_date' && (
            <Typography.Text type="secondary" className="block text-xs">
              {d.detail}
            </Typography.Text>
          )}
        </>
      ),
    },
    {
      title: 'Last updated',
      key: 'updated',
      render: (_, d) => (d.updated_at ? <Tooltip title={fmtTime(d.updated_at)}>{fromNow(d.updated_at)}</Tooltip> : 'Not yet'),
    },
    { title: 'Signs in as', key: 'via', render: (_, d) => d.via_username ?? 'account deleted' },
    {
      title: 'Restart',
      key: 'restart',
      render: (_, d) =>
        d.kind === 'service' ? (
          <Switch
            size="small"
            aria-label={`Restart ${d.name} after a change`}
            checked={d.restart}
            disabled={!canManage || setRestart.isPending}
            onChange={(restart) => setRestart.mutate({ id: d.id, restart })}
          />
        ) : null,
    },
    ...(canManage
      ? [
          {
            title: '',
            key: 'actions',
            render: (_: unknown, d: Dependency) => (
              <Space size={4}>
                <Button
                  variant="admin"
                  size="small"
                  loading={updateNow.isPending && updateNow.variables === d.id}
                  onClick={() => updateNow.mutate(d.id)}
                >
                  Update now
                </Button>
                <Button variant="admin" size="small" onClick={() => setRemoving(d)}>
                  Remove
                </Button>
              </Space>
            ),
          },
        ]
      : []),
  ];

  return (
    <>
      <div className="mb-3 flex items-start justify-between gap-3">
        <Text variant="caption">
          Services, scheduled tasks and IIS application pools keep their own copy of the password. PAMX gives these the
          new one after every change.
        </Text>
        {canManage && (
          <Button variant="primary" size="small" icon={<PlusOutlined />} onClick={() => setAdding(true)}>
            Find and add
          </Button>
        )}
      </div>
      <DataTable<Dependency>
        rowKey="id"
        loading={query.isLoading}
        dataSource={query.data}
        pagination={false}
        columns={columns}
        locale={{ emptyText: 'Nothing added yet.' }}
      />
      {adding && <AddDependenciesModal account={account} onClose={() => setAdding(false)} />}
      <ConfirmModal
        open={!!removing}
        title={`Stop updating ${removing?.name}? It keeps the password it has now.`}
        confirmLabel="Remove"
        onCancel={() => setRemoving(null)}
        onConfirm={async () => {
          if (!removing) return;
          try {
            await remove.mutateAsync(removing.id);
            setRemoving(null);
          } catch {
            // apiClient's interceptor already toasted the failure.
          }
        }}
      />
    </>
  );
}

export default DependenciesTab;
