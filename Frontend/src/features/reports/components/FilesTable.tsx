import { DownloadOutlined } from '@ant-design/icons';
import { Tooltip, type TableProps } from 'antd';
import { Button, DataTable } from '@/components';
import { useDownloadReport, useReportFiles } from '@/features/reports/hooks';
import { describePeriod, kindLabel } from '@/features/reports/schemas/reportSchemas';
import { usePagination } from '@/hooks';
import { tableStateProps } from '@/lib/tableStateProps';
import type { ReportFile } from '@/services/reports-services';
import { fmtTime, fromNow } from '@/utils/format';

const size = (bytes: number) =>
  bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;

export function FilesTable() {
  const { page, page_size, paginationFor } = usePagination({ defaultPageSize: 25 });
  const query = useReportFiles({ page, page_size });
  const { mutate: download, isPending, variables } = useDownloadReport();
  const columns: TableProps<ReportFile>['columns'] = [
    {
      title: 'Report',
      key: 'name',
      render: (_, f) => (
        <>
          <div>{f.name}</div>
          <div className="text-xs opacity-65">{kindLabel(f.kind)}</div>
        </>
      ),
    },
    { title: 'Covers', key: 'period', render: (_, f) => describePeriod(f.period_from, f.period_to) },
    {
      title: 'Rows',
      key: 'rows',
      render: (_, f) => (
        <>
          <div>{f.row_count.toLocaleString()}</div>
          {f.truncated && <div className="text-xs opacity-65">Newest only, there were more</div>}
        </>
      ),
    },
    {
      title: 'Made',
      key: 'created_at',
      render: (_, f) => <Tooltip title={fmtTime(f.created_at)}>{fromNow(f.created_at)}</Tooltip>,
    },
    {
      title: '',
      key: 'actions',
      width: 170,
      render: (_, f) => (
        <Button
          variant="primary"
          size="small"
          icon={<DownloadOutlined />}
          loading={isPending && variables?.id === f.id}
          onClick={() => download(f)}
        >
          CSV ({size(f.size_bytes)})
        </Button>
      ),
    },
  ];
  return (
    <DataTable<ReportFile>
      rowKey="id"
      {...tableStateProps(query, "Couldn't load the reports")}
      dataSource={query.data?.data}
      pagination={paginationFor(query.data?.total)}
      columns={columns}
      locale={{ emptyText: 'No reports yet. Add a schedule, or make one now.' }}
      scroll={{ x: 'max-content' }}
    />
  );
}

export default FilesTable;
