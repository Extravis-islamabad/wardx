import { Space, Tooltip, type TableProps } from 'antd';
import { Button, DataTable, StatusTag } from '@/components';
import { StatusVariant } from '@/constants/enums/status';
import { useTestLogReceiver, type useLogReceivers } from '@/features/log-forwarding/hooks';
import { tableStateProps } from '@/lib/tableStateProps';
import type { LogReceiver } from '@/services/log-receivers-services';
import { fmtTime, fromNow } from '@/utils/format';

interface LogReceiversTableProps {
  query: ReturnType<typeof useLogReceivers>;
  onEdit: (receiver: LogReceiver) => void;
  onDelete: (receiver: LogReceiver) => void;
}

export function LogReceiversTable({ query, onEdit, onDelete }: LogReceiversTableProps) {
  const { mutate: test, isPending, variables } = useTestLogReceiver();
  const columns: TableProps<LogReceiver>['columns'] = [
    {
      title: 'Log server',
      key: 'name',
      render: (_, r) => (
        <>
          {r.name}
          <div className="text-xs opacity-65">
            {r.host}:{r.port} · {r.transport.toUpperCase()} · {r.format.toUpperCase()}
          </div>
        </>
      ),
    },
    {
      title: 'State',
      key: 'state',
      render: (_, r) => (
        <>
          {!r.enabled ? (
            <StatusTag label="Off" />
          ) : r.last_problem ? (
            <StatusTag label="Not reached" variant={StatusVariant.DANGER} />
          ) : r.last_sent_at ? (
            <StatusTag label="Working" variant={StatusVariant.SUCCESS} />
          ) : (
            <StatusTag label="Nothing sent yet" />
          )}
          {r.last_problem && (
            <div className="mt-1 max-w-72 text-xs whitespace-normal">
              {r.last_problem}
              {r.failing_since && ` (since ${fmtTime(r.failing_since)})`}
            </div>
          )}
        </>
      ),
    },
    {
      title: 'Last sent',
      key: 'last',
      render: (_, r) =>
        r.last_sent_at ? <Tooltip title={fmtTime(r.last_sent_at)}>{fromNow(r.last_sent_at)}</Tooltip> : 'Not yet',
    },
    { title: 'Waiting', key: 'waiting', width: 110, render: (_, r) => r.waiting.toLocaleString() },
    {
      title: '',
      key: 'actions',
      width: 220,
      render: (_, r) => (
        <Space size={4}>
          <Button
            variant="admin"
            size="small"
            loading={isPending && variables === r.id}
            onClick={() => test(r.id)}
          >
            Test
          </Button>
          <Button variant="admin" size="small" onClick={() => onEdit(r)}>
            Edit
          </Button>
          <Button variant="admin" size="small" onClick={() => onDelete(r)}>
            Remove
          </Button>
        </Space>
      ),
    },
  ];
  return (
    <DataTable<LogReceiver>
      rowKey="id"
      {...tableStateProps(query, "Couldn't load the log servers")}
      dataSource={query.data}
      pagination={false}
      columns={columns}
      locale={{ emptyText: 'No log server yet. The activity log stays in PAMX only.' }}
      scroll={{ x: 'max-content' }}
    />
  );
}

export default LogReceiversTable;
