import { Space, Tooltip, type TableProps } from 'antd';
import { Button, DataTable, StatusTag } from '@/components';
import { StatusVariant } from '@/constants/enums/status';
import { isMaking, useRunSchedule, type useSchedules } from '@/features/reports/hooks';
import { describeSchedule, kindLabel } from '@/features/reports/schemas/reportSchemas';
import { tableStateProps } from '@/lib/tableStateProps';
import type { Schedule } from '@/services/reports-services';
import { fmtTime, fromNow } from '@/utils/format';

interface SchedulesTableProps {
  query: ReturnType<typeof useSchedules>;
  onEdit: (schedule: Schedule) => void;
  onDelete: (schedule: Schedule) => void;
}

export function SchedulesTable({ query, onEdit, onDelete }: SchedulesTableProps) {
  const { mutate: run, isPending, variables } = useRunSchedule();
  const columns: TableProps<Schedule>['columns'] = [
    {
      title: 'Report',
      key: 'name',
      render: (_, s) => (
        <>
          <div>{s.name}</div>
          <div className="text-xs opacity-65">{kindLabel(s.kind)}</div>
        </>
      ),
    },
    {
      title: 'Made',
      key: 'when',
      render: (_, s) => (
        <>
          <div>{describeSchedule(s)}</div>
          <div className="text-xs opacity-65">
            {s.due_at && !isMaking(s) ? `Next: ${fmtTime(s.due_at)}` : !s.due_at && 'Paused'}
          </div>
        </>
      ),
    },
    {
      title: 'Last one',
      key: 'last',
      render: (_, s) =>
        isMaking(s) ? (
          <StatusTag label="Being made" variant={StatusVariant.INFO} />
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
          'None yet'
        ),
    },
    { title: 'Told', key: 'recipients', render: (_, s) => (s.recipients.length ? s.recipients.length : 'Nobody') },
    { title: 'Runs as', dataIndex: 'owner_name' },
    {
      title: '',
      key: 'actions',
      width: 240,
      render: (_, s) => (
        <Space size={4}>
          <Button
            variant="primary"
            size="small"
            disabled={isMaking(s)}
            loading={isPending && variables === s.id}
            onClick={() => run(s.id)}
          >
            Make now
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
    <DataTable<Schedule>
      rowKey="id"
      {...tableStateProps(query, "Couldn't load the schedules")}
      dataSource={query.data}
      pagination={false}
      columns={columns}
      locale={{ emptyText: 'No schedules yet.' }}
      scroll={{ x: 'max-content' }}
    />
  );
}

export default SchedulesTable;
