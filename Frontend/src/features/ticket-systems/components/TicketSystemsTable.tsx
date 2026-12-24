import { Space, Tooltip, type TableProps } from 'antd';
import { Button, DataTable, StatusTag } from '@/components';
import { StatusVariant } from '@/constants/enums/status';
import type { useTicketSystems } from '@/features/ticket-systems/hooks';
import { KIND_LABEL } from '@/features/ticket-systems/schemas/ticketSystemSchemas';
import { tableStateProps } from '@/lib/tableStateProps';
import type { TicketSystem } from '@/services/ticket-systems-services';
import { fmtTime, fromNow } from '@/utils/format';

interface TicketSystemsTableProps {
  query: ReturnType<typeof useTicketSystems>;
  onLookUp: (system: TicketSystem) => void;
  onEdit: (system: TicketSystem) => void;
  onDelete: (system: TicketSystem) => void;
}

const asks = (s: TicketSystem) =>
  [
    'The ticket is there and open',
    s.assigned_only ? 'It is assigned to the requester' : null,
    s.write_notes ? 'Decisions are written on it' : null,
  ].filter((x): x is string => !!x);

export function TicketSystemsTable({ query, onLookUp, onEdit, onDelete }: TicketSystemsTableProps) {
  const columns: TableProps<TicketSystem>['columns'] = [
    {
      title: 'System',
      key: 'name',
      render: (_, s) => (
        <>
          <Space size={6}>
            {s.name}
            {!s.enabled && <StatusTag label="Off" />}
          </Space>
          <div className="text-xs opacity-65">
            {KIND_LABEL[s.kind]} · {s.url.replace('https://', '')}
          </div>
        </>
      ),
    },
    { title: 'Checks', key: 'checks', render: (_, s) => asks(s).map((line) => <div key={line}>{line}</div>) },
    { title: 'Folders', dataIndex: 'folders', key: 'folders', width: 90 },
    {
      title: 'Last time',
      key: 'last',
      render: (_, s) => (
        <>
          {s.last_checked_at ? (
            <Tooltip title={fmtTime(s.last_checked_at)}>{fromNow(s.last_checked_at)}</Tooltip>
          ) : (
            'Not yet'
          )}
          {s.last_problem && (
            <div className="mt-1 flex w-60 items-start gap-1.5 text-xs whitespace-normal">
              <StatusTag label="Problem" variant={StatusVariant.DANGER} />
              <span>{s.last_problem}</span>
            </div>
          )}
        </>
      ),
    },
    {
      title: '',
      key: 'actions',
      width: 220,
      render: (_, s) => (
        <Space size={4}>
          <Button variant="admin" size="small" onClick={() => onLookUp(s)}>
            Look up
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
    <DataTable<TicketSystem>
      rowKey="id"
      {...tableStateProps(query, "Couldn't load the ticket systems")}
      dataSource={query.data}
      pagination={false}
      columns={columns}
      locale={{ emptyText: 'No ticket system yet. Without one, tickets are only checked for their format.' }}
      scroll={{ x: 'max-content' }}
    />
  );
}

export default TicketSystemsTable;
