import { Space, Tooltip, type TableProps } from 'antd';
import { Button, DataTable, StatusTag } from '@/components';
import { StatusVariant } from '@/constants/enums/status';
import { isScanning, useScan, type useSources } from '@/features/discovery/hooks';
import { SCHEDULES } from '@/features/discovery/schemas/discoverySchemas';
import { tableStateProps } from '@/lib/tableStateProps';
import type { Source } from '@/services/discovery-services';
import { fmtTime, fromNow } from '@/utils/format';

interface SourcesTableProps {
  query: ReturnType<typeof useSources>;
  onEdit: (source: Source) => void;
  onDelete: (source: Source) => void;
}

const repeats = (s: Source) =>
  s.interval_hours
    ? (SCHEDULES.find((o) => o.value === s.interval_hours)?.label ?? `Every ${s.interval_hours} hours`)
    : 'When started by hand';

export function SourcesTable({ query, onEdit, onDelete }: SourcesTableProps) {
  const { mutate: scan, isPending, variables } = useScan();
  const columns: TableProps<Source>['columns'] = [
    {
      title: 'Source',
      key: 'name',
      render: (_, s) => (
        <>
          <div>{s.name}</div>
          <div className="text-xs opacity-65">
            {s.kind === 'network' ? s.cidrs.join(', ') : `Credentials, as ${s.account_label ?? ''}`}
          </div>
        </>
      ),
    },
    {
      title: 'Repeats',
      key: 'interval',
      render: (_, s) => (
        <>
          <div>{repeats(s)}</div>
          {s.interval_hours && !s.due_at && !s.started_at && <div className="text-xs opacity-65">Paused</div>}
        </>
      ),
    },
    {
      title: 'Last scan',
      key: 'last',
      render: (_, s) =>
        isScanning(s) ? (
          <StatusTag label="Scanning" variant={StatusVariant.INFO} />
        ) : s.last_run_at ? (
          <>
            <Space size={6}>
              <StatusTag
                label={s.last_ok ? 'Done' : 'Failed'}
                variant={s.last_ok ? StatusVariant.SUCCESS : StatusVariant.DANGER}
              />
              <Tooltip title={fmtTime(s.last_run_at)}>{fromNow(s.last_run_at)}</Tooltip>
            </Space>
            <div className="max-w-md text-xs opacity-65">{s.last_detail}</div>
          </>
        ) : (
          'Never'
        ),
    },
    { title: 'New', dataIndex: 'new_count', width: 70 },
    { title: 'Runs as', dataIndex: 'owner_name' },
    {
      title: '',
      key: 'actions',
      width: 230,
      render: (_, s) => (
        <Space size={4}>
          <Button
            variant="primary"
            size="small"
            disabled={isScanning(s)}
            loading={isPending && variables === s.id}
            onClick={() => scan(s.id)}
          >
            Scan now
          </Button>
          <Button variant="admin" size="small" onClick={() => onEdit(s)}>
            Edit
          </Button>
          <Button variant="admin" size="small" onClick={() => onDelete(s)}>
            Remove
          </Button>
        </Space>
      ),
    },
  ];
  return (
    <DataTable<Source>
      rowKey="id"
      {...tableStateProps(query, "Couldn't load the sources")}
      dataSource={query.data}
      pagination={false}
      columns={columns}
      locale={{ emptyText: 'No sources yet. Add one to start looking.' }}
      scroll={{ x: 'max-content' }}
    />
  );
}

export default SourcesTable;
