import { Space, Typography, type TableProps } from 'antd';
import { Button, DataTable, StatusTag } from '@/components';
import { StatusVariant } from '@/constants/enums/status';
import type { useCompanies } from '@/features/companies/hooks';
import { tableStateProps } from '@/lib/tableStateProps';
import type { Company, CompanyState } from '@/services/identity-services';
import { fmtTime } from '@/utils/format';

const STATE: Record<CompanyState, { label: string; variant: StatusVariant }> = {
  active: { label: 'active', variant: StatusVariant.SUCCESS },
  suspended: { label: 'suspended', variant: StatusVariant.WARNING },
  provisioning: { label: 'not finished', variant: StatusVariant.NEUTRAL },
};

interface CompaniesTableProps {
  query: ReturnType<typeof useCompanies>;
  onRename: (company: Company) => void;
  onSuspend: (company: Company) => void;
  onResume: (company: Company) => void;
}

export function CompaniesTable({ query, onRename, onSuspend, onResume }: CompaniesTableProps) {
  const columns: TableProps<Company>['columns'] = [
    {
      title: 'Company',
      key: 'name',
      render: (_, c) => (
        <Space size={6}>
          {c.name}
          {c.is_default && <StatusTag label="runs PAMX" variant={StatusVariant.NEUTRAL} />}
        </Space>
      ),
    },
    {
      title: 'Code',
      key: 'code',
      render: (_, c) => (c.is_default ? 'none needed' : <Typography.Text code>{c.code}</Typography.Text>),
    },
    { title: 'Status', key: 'state', render: (_, c) => <StatusTag {...STATE[c.state]} /> },
    { title: 'Added', key: 'created_at', render: (_, c) => fmtTime(c.created_at) },
    {
      title: '',
      key: 'actions',
      width: 200,
      render: (_, c) => (
        <Space size={4}>
          <Button variant="admin" size="small" onClick={() => onRename(c)}>
            Rename
          </Button>
          {!c.is_default && c.state === 'active' && (
            <Button variant="danger" size="small" onClick={() => onSuspend(c)}>
              Suspend
            </Button>
          )}
          {c.state === 'suspended' && (
            <Button variant="admin" size="small" onClick={() => onResume(c)}>
              Resume
            </Button>
          )}
        </Space>
      ),
    },
  ];
  return (
    <DataTable<Company>
      rowKey="id"
      {...tableStateProps(query, "Couldn't load companies")}
      dataSource={query.data}
      pagination={false}
      columns={columns}
    />
  );
}

export default CompaniesTable;
