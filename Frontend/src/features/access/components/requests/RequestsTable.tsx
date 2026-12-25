import { Grid, Space, Typography, type TablePaginationConfig, type TableProps } from 'antd';
import { Button, DataTable, StatusTag } from '@/components';
import { RequestStatus } from '@/constants/enums/access';
import { StatusVariant } from '@/constants/enums/status';
import { tableStateProps } from '@/lib/tableStateProps';
import type { AccessRequest } from '@/services/access-services';
import { fmtTime, fromNow } from '@/utils/format';
import type { useRequests } from '@/features/access/hooks';
import { RequestHistory, RequestLevels } from './RequestProgress';

interface RequestsTableProps {
  query: ReturnType<typeof useRequests>;
  pagination: TablePaginationConfig;
  currentUserId?: string;
  /** The list is the user's decision queue: every row is decidable by them now. */
  canDecide: boolean;
  checkingOutId: string | null;
  onDecide: (request: AccessRequest, approve: boolean) => void;
  onCheckout: (request: AccessRequest) => void;
  onCancel: (request: AccessRequest) => void;
}

export function RequestsTable({
  query,
  pagination,
  currentUserId,
  canDecide,
  checkingOutId,
  onDecide,
  onCheckout,
  onCancel,
}: RequestsTableProps) {
  const phone = !(Grid.useBreakpoint().md ?? true);
  const columns: NonNullable<TableProps<AccessRequest>['columns']> = [
    {
      title: 'Credential',
      key: 'account',
      render: (_, r) => (
        <>
          <b>{r?.account?.username}</b>@{r?.account?.target_name}
        </>
      ),
    },
    { title: 'Requester', key: 'requester', render: (_, r) => r?.requester?.full_name || r?.requester?.username },
    {
      title: 'Reason',
      key: 'reason',
      render: (_, r) => (
        <Space size={4} wrap>
          {r?.reason}
          {r?.ticket_ref && <StatusTag label={r.ticket_ref} variant={StatusVariant.OUTLINE} />}
        </Space>
      ),
    },
    { title: 'Duration', key: 'duration', render: (_, r) => `${r?.duration_minutes} min` },
    {
      title: 'Requested',
      dataIndex: 'created_at',
      key: 'created_at',
      render: (v: string) => <span title={fmtTime(v)}>{fromNow(v)}</span>,
    },
    { title: 'Folder', key: 'safe', render: (_, r) => r?.account?.safe_name ?? '—' },
    {
      title: 'Approval',
      key: 'levels',
      render: (_, r) => <RequestLevels request={r} />,
    },
    {
      title: 'Status',
      key: 'status',
      render: (_, r) => (
        <Space orientation="vertical" size={0}>
          <StatusTag label={r?.status} />
          {r?.decided_by && (
            <Typography.Text type="secondary" className="text-xs">
              last by {r.decided_by.username}
              {r?.decision_note ? `: ${r.decision_note}` : ''}
            </Typography.Text>
          )}
        </Space>
      ),
    },
    {
      title: '',
      key: 'actions',
      width: 220,
      render: (_, r) => {
        const mine = r?.requester?.id === currentUserId;
        return (
          <Space>
            {r?.status === RequestStatus.PENDING && canDecide && !mine && (
              <>
                <Button variant="primary" size="small" onClick={() => onDecide(r, true)}>
                  Approve
                </Button>
                <Button variant="danger" size="small" onClick={() => onDecide(r, false)}>
                  Deny
                </Button>
              </>
            )}
            {r?.status === RequestStatus.APPROVED && mine && (
              <Button variant="primary" size="small" loading={checkingOutId === r.id} onClick={() => onCheckout(r)}>
                Get access
              </Button>
            )}
            {(r?.status === RequestStatus.PENDING || r?.status === RequestStatus.APPROVED) && mine && (
              <Button variant="admin" size="small" onClick={() => onCancel(r)}>
                Cancel
              </Button>
            )}
          </Space>
        );
      },
    },
  ];

  // On a phone everything of a request is in one cell, so its buttons are not off the screen.
  const together: typeof columns = [
    {
      key: 'request',
      render: (_, r, i) => (
        <div className="flex flex-col gap-1">
          <div className="flex items-start justify-between gap-2">
            <span className="break-all">
              <b>{r?.account?.username}</b>@{r?.account?.target_name}
            </span>
            <StatusTag label={r?.status} />
          </div>
          <span>{r?.reason}</span>
          <Typography.Text type="secondary" className="text-xs">
            {r?.requester?.full_name || r?.requester?.username} · {r?.duration_minutes} min · {fromNow(r?.created_at)}
            {r?.ticket_ref && ` · ${r.ticket_ref}`}
          </Typography.Text>
          {columns.find((c) => c.key === 'actions')?.render?.(null, r, i) as JSX.Element}
        </div>
      ),
    },
  ];

  return (
    <DataTable<AccessRequest>
      rowKey="id"
      {...tableStateProps(query, "Couldn't load access requests")}
      dataSource={query?.data?.data}
      pagination={pagination}
      columns={phone ? together : columns}
      showHeader={!phone}
      expandable={{ expandedRowRender: (r) => <RequestHistory request={r} /> }}
    />
  );
}

export default RequestsTable;
