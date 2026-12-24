import type { TableProps, TablePaginationConfig } from 'antd';
import { DataTable, StatusTag } from '@/components';
import { tableStateProps } from '@/lib/tableStateProps';
import { describeAction } from '@/features/audit/describeAction';
import { fmtTime } from '@/utils/format';
import type { AuditEvent } from '@/services/audit-services';
import type { useAuditEvents } from '@/features/audit/hooks';

/** The kind of object and its name: the current one, or the one noted when it happened. */
const objectName = (e: AuditEvent): string => {
  const kind = e.object_type === 'safe' ? 'folder' : e.object_type?.replace(/_/g, ' ');
  const name = e.object_name ?? e.details?.name ?? e.details?.username;
  return [kind, typeof name === 'string' ? name : undefined].filter(Boolean).join(': ') || '—';
};

const columns: TableProps<AuditEvent>['columns'] = [
  // The hash-chain sequence is the event's own public number, not an internal key.
  { title: '#', dataIndex: 'seq', key: 'seq', width: 70 },
  { title: 'Time', dataIndex: 'occurred_at', key: 'occurred_at', render: fmtTime, width: 180 },
  { title: 'Actor', dataIndex: 'actor_name', key: 'actor_name' },
  {
    title: 'Action',
    key: 'action',
    render: (_, e) => (
      <>
        <div>{describeAction(e.action, e.object_type)}</div>
        <code className="text-xs text-(--muted-foreground)">{e.action}</code>
      </>
    ),
  },
  { title: 'Object', key: 'object', render: (_, e) => objectName(e) },
  { title: 'Outcome', dataIndex: 'outcome', key: 'outcome', render: (o: string) => <StatusTag label={o} /> },
  { title: 'Source IP', dataIndex: 'source_ip', key: 'source_ip', render: (v: string | null) => v ?? '—' },
];

export function AuditTable({
  query,
  pagination,
}: {
  query: ReturnType<typeof useAuditEvents>;
  pagination: TablePaginationConfig;
}) {
  return (
    <DataTable<AuditEvent>
      rowKey="seq"
      size="small"
      {...tableStateProps(query, "Couldn't load the activity log")}
      dataSource={query?.data?.data}
      pagination={pagination}
      expandable={{
        expandedRowRender: (e) => (
          <pre className="m-0 text-xs">
            {JSON.stringify({ ...e?.details, object_id: e?.object_id, hash: e?.hash }, null, 2)}
          </pre>
        ),
      }}
      columns={columns}
    />
  );
}

export default AuditTable;
