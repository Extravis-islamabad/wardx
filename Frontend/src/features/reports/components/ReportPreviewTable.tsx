import { Alert, type TableProps } from 'antd';
import { DataTable } from '@/components';
import { showCell } from '@/features/reports/schemas/customReports';
import type { ReportCell, ReportPreview } from '@/services/reports-services';

interface Row {
  key: number;
  cells: ReportCell[];
}

export function ReportPreviewTable({ preview, loading }: { preview: ReportPreview | undefined; loading: boolean }) {
  const columns: TableProps<Row>['columns'] = preview?.columns.map((c, at) => ({
    title: c.label,
    key: c.key,
    align: c.type === 'number' ? 'right' : undefined,
    render: (_, row) => {
      const shown = showCell(c.type, row.cells[at] ?? null);
      return (
        <div className="max-w-xs truncate" title={shown}>
          {shown}
        </div>
      );
    },
  }));
  return (
    <div className="min-w-0">
      {preview?.more && (
        <Alert
          className="!mb-3"
          type="info"
          showIcon
          title={`The first ${preview.rows.length} rows. Download the report for all of them.`}
        />
      )}
      <DataTable<Row>
        rowKey="key"
        loading={loading}
        dataSource={preview?.rows.map((cells, key) => ({ key, cells }))}
        columns={columns ?? []}
        pagination={{ pageSize: 25, hideOnSinglePage: true, showSizeChanger: false }}
        locale={{ emptyText: preview ? 'Nothing matches.' : 'Choose what to look at, then press Show.' }}
        scroll={{ x: 'max-content' }}
      />
    </div>
  );
}

export default ReportPreviewTable;
