import { Space, type TableProps } from 'antd';
import { Button, DataTable, StatusTag } from '@/components';
import { platformLabel } from '@/constants/enums/inventory';
import { StatusVariant } from '@/constants/enums/status';
import type { useRules } from '@/features/discovery/hooks';
import { tableStateProps } from '@/lib/tableStateProps';
import type { Rule } from '@/services/discovery-services';

interface RulesTableProps {
  query: ReturnType<typeof useRules>;
  onEdit: (rule: Rule) => void;
  onDelete: (rule: Rule) => void;
}

const matching = (r: Rule) =>
  [
    r.privileged_only && 'privileged',
    r.kind === 'account' ? 'accounts' : 'systems',
    r.pattern !== '*' && `like ${r.pattern}`,
    r.platform && `on ${platformLabel(r.platform)}`,
  ]
    .filter(Boolean)
    .join(' ');

export function RulesTable({ query, onEdit, onDelete }: RulesTableProps) {
  const columns: TableProps<Rule>['columns'] = [
    { title: 'Order', dataIndex: 'position', width: 70 },
    {
      title: 'Rule',
      key: 'name',
      render: (_, r) => (
        <Space size={6}>
          {r.name}
          {!r.enabled && <StatusTag label="Off" variant={StatusVariant.NEUTRAL} />}
        </Space>
      ),
    },
    { title: 'For new', key: 'for', render: (_, r) => matching(r) },
    {
      title: 'Does',
      key: 'does',
      render: (_, r) => (r.action === 'ignore' ? 'Ignore' : r.safe_name ? `Import into ${r.safe_name}` : 'Import'),
    },
    { title: 'Runs as', dataIndex: 'owner_name' },
    {
      title: '',
      key: 'actions',
      width: 150,
      render: (_, r) => (
        <Space size={4}>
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
    <>
      <p className="mb-3 opacity-65">
        After every scan the first rule that fits a new finding decides. Without one, it waits for you under Found.
      </p>
      <DataTable<Rule>
        rowKey="id"
        {...tableStateProps(query, "Couldn't load the rules")}
        dataSource={query.data}
        pagination={false}
        columns={columns}
        locale={{ emptyText: 'No rules. Everything found waits for you.' }}
        scroll={{ x: 'max-content' }}
      />
    </>
  );
}

export default RulesTable;
