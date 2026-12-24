import { Space, type TableProps } from 'antd';
import { useNavigate } from 'react-router-dom';
import { Button, DataTable } from '@/components';
import { useDatasets, useExportReport, type useCustomReports } from '@/features/reports/hooks';
import { buildPath } from '@/features/reports/schemas/reportPaths';
import { tableStateProps } from '@/lib/tableStateProps';
import type { CustomReport } from '@/services/reports-services';
import { fmtTime } from '@/utils/format';

interface CustomReportsTableProps {
  query: ReturnType<typeof useCustomReports>;
  onSchedule: (report: CustomReport) => void;
  onDelete: (report: CustomReport) => void;
}

export function CustomReportsTable({ query, onSchedule, onDelete }: CustomReportsTableProps) {
  const navigate = useNavigate();
  const datasets = useDatasets();
  const { mutate: exportReport, isPending, variables } = useExportReport();
  const about = (key: string) => datasets.data?.find((d) => d.key === key);

  const columns: TableProps<CustomReport>['columns'] = [
    {
      title: 'Report',
      key: 'name',
      render: (_, r) => (
        <>
          <div>{r.name}</div>
          {r.description && <div className="max-w-md text-xs opacity-65">{r.description}</div>}
        </>
      ),
    },
    {
      title: 'About',
      key: 'about',
      render: (_, r) => about(r.definition.dataset)?.label ?? 'Something you may not see',
    },
    {
      title: 'Saved',
      key: 'saved',
      render: (_, r) => (
        <>
          <div>{fmtTime(r.updated_at)}</div>
          <div className="text-xs opacity-65">by {r.owner_name}</div>
        </>
      ),
    },
    { title: 'Schedules', dataIndex: 'schedules', key: 'schedules', width: 100 },
    {
      title: '',
      key: 'actions',
      width: 330,
      render: (_, r) => {
        const open = !!about(r.definition.dataset);
        return (
          <Space size={4}>
            <Button
              variant="primary"
              size="small"
              disabled={!open}
              onClick={() => navigate(buildPath(r.id))}
            >
              Open
            </Button>
            <Button
              variant="admin"
              size="small"
              disabled={!open}
              loading={isPending && variables.name === r.name}
              onClick={() => exportReport({ name: r.name, definition: r.definition })}
            >
              Download
            </Button>
            <Button variant="admin" size="small" disabled={!open} onClick={() => onSchedule(r)}>
              Schedule
            </Button>
            <Button variant="admin" size="small" onClick={() => onDelete(r)}>
              Remove
            </Button>
          </Space>
        );
      },
    },
  ];
  return (
    <DataTable<CustomReport>
      rowKey="id"
      {...tableStateProps(query, "Couldn't load the reports")}
      dataSource={query.data}
      pagination={false}
      columns={columns}
      locale={{ emptyText: 'No reports of your own yet. Build one, or start from a ready-made one.' }}
      scroll={{ x: 'max-content' }}
    />
  );
}

export default CustomReportsTable;
