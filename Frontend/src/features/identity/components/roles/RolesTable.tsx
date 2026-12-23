import { Space, type TableProps } from 'antd';
import { Button, DataTable, StatusTag } from '@/components';
import { StatusVariant } from '@/constants/enums/status';
import type { useRoles } from '@/features/identity/hooks';
import { tableStateProps } from '@/lib/tableStateProps';
import type { RoleInfo } from '@/services/identity-services';
import { PermissionPicker } from './PermissionPicker';

interface RolesTableProps {
  query: ReturnType<typeof useRoles>;
  onCopy: (role: RoleInfo) => void;
  onEdit: (role: RoleInfo) => void;
  onDelete: (role: RoleInfo) => void;
}

/** Built-in and custom roles; a row opens to show exactly what the role allows. */
export function RolesTable({ query, onCopy, onEdit, onDelete }: RolesTableProps) {
  const columns: TableProps<RoleInfo>['columns'] = [
    {
      title: 'Role',
      key: 'name',
      render: (_, r) => (
        <Space size={6}>
          {r.name}
          {r.key && <StatusTag label="built-in" variant={StatusVariant.NEUTRAL} />}
        </Space>
      ),
    },
    { title: 'Description', dataIndex: 'description', key: 'description', render: (v: string | null) => v ?? '—' },
    { title: 'People', dataIndex: 'user_count', key: 'user_count', width: 90 },
    {
      title: 'MFA',
      key: 'mfa',
      width: 110,
      render: (_, r) => (r.requires_mfa ? <StatusTag label="required" variant={StatusVariant.SUCCESS} /> : 'Optional'),
    },
    {
      title: '',
      key: 'actions',
      width: 220,
      render: (_, r) => (
        <Space size={4}>
          <Button variant="admin" size="small" onClick={() => onCopy({ ...r, id: null })}>
            Copy
          </Button>
          {r.id && (
            <>
              <Button variant="admin" size="small" onClick={() => onEdit(r)}>
                Edit
              </Button>
              <Button variant="admin" size="small" disabled={r.user_count > 0} onClick={() => onDelete(r)}>
                Delete
              </Button>
            </>
          )}
        </Space>
      ),
    },
  ];
  return (
    <DataTable<RoleInfo>
      rowKey={(r) => r.id ?? r.key ?? r.name}
      {...tableStateProps(query, "Couldn't load roles")}
      dataSource={query.data}
      pagination={false}
      expandable={{
        expandRowByClick: true,
        expandedRowRender: (r) => (
          <div className="py-2">
            <PermissionPicker value={r.permissions} />
          </div>
        ),
      }}
      columns={columns}
    />
  );
}

export default RolesTable;
