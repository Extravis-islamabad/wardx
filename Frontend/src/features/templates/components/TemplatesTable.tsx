import { LockOutlined } from '@ant-design/icons';
import { Space, Tag, type TableProps } from 'antd';
import { Button, DataTable } from '@/components';
import { SECRET_TYPES } from '@/constants/enums/inventory';
import type { useTemplates } from '@/features/templates/hooks';
import { tableStateProps } from '@/lib/tableStateProps';
import type { SecretTemplate } from '@/services/inventory-services';

interface TemplatesTableProps {
  query: ReturnType<typeof useTemplates>;
  onEdit: (template: SecretTemplate) => void;
  onDelete: (template: SecretTemplate) => void;
}

export function TemplatesTable({ query, onEdit, onDelete }: TemplatesTableProps) {
  const columns: TableProps<SecretTemplate>['columns'] = [
    {
      title: 'Template',
      key: 'name',
      render: (_, t) => (
        <>
          <div>{t.name}</div>
          {t.description && <div className="text-xs opacity-65">{t.description}</div>}
        </>
      ),
    },
    {
      title: 'Main secret',
      key: 'secret_type',
      width: 170,
      render: (_, t) => SECRET_TYPES.find((s) => s.value === t.secret_type)?.label ?? t.secret_type,
    },
    {
      title: 'Extra fields',
      key: 'fields',
      render: (_, t) => (
        <Space size={4} wrap>
          {t.fields.map((f) => (
            <Tag key={f.key} icon={f.secret ? <LockOutlined aria-label="secret" /> : undefined}>
              {f.label}
              {f.required && ' *'}
            </Tag>
          ))}
          {t.fields.length === 0 && 'None'}
        </Space>
      ),
    },
    { title: 'Credentials', dataIndex: 'account_count', key: 'account_count', width: 100 },
    {
      title: '',
      key: 'actions',
      width: 150,
      render: (_, t) => (
        <Space size={4}>
          <Button variant="admin" size="small" onClick={() => onEdit(t)}>
            Edit
          </Button>
          <Button variant="admin" size="small" disabled={t.account_count > 0} onClick={() => onDelete(t)}>
            Delete
          </Button>
        </Space>
      ),
    },
  ];
  return (
    <DataTable<SecretTemplate>
      rowKey="id"
      {...tableStateProps(query, "Couldn't load templates")}
      dataSource={query.data}
      pagination={false}
      columns={columns}
    />
  );
}

export default TemplatesTable;
