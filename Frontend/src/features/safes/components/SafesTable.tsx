import { Space, Typography, type TablePaginationConfig, type TableProps } from 'antd';
import { Button, DataTable, StatusTag } from '@/components';
import { SafePermission } from '@/constants/enums/safes';
import { StatusVariant } from '@/constants/enums/status';
import { tableStateProps } from '@/lib/tableStateProps';
import type { Safe } from '@/services/safes-services';
import { useFolders, type useSafes } from '@/features/safes/hooks';
import { folderTrail } from '@/features/safes/folderTree';
import { SafeHealthTag } from './SafeHealthTag';

interface SafesTableProps {
  query: ReturnType<typeof useSafes>;
  pagination: TablePaginationConfig;
  /** safes.manage: edit any safe, see health, manage any safe's members. */
  canManage: boolean;
  onEdit: (safe: Safe) => void;
  onMembers: (safe: Safe) => void;
  onMove: (safe: Safe) => void;
}

export function SafesTable({ query, pagination, canManage, onEdit, onMembers, onMove }: SafesTableProps) {
  const folders = useFolders();
  const columns: TableProps<Safe>['columns'] = [
    {
      title: 'Folder',
      key: 'name',
      render: (_, s) => (
        <Space size={4} wrap>
          <Typography.Text strong className="whitespace-nowrap">{s?.name}</Typography.Text>
          {s?.inherit_permissions && <StatusTag label="shares members" variant={StatusVariant.OUTLINE} />}
          {s?.inherit_policy && <StatusTag label="shares policies" variant={StatusVariant.OUTLINE} />}
          {!s?.is_active && <StatusTag label="inactive" variant={StatusVariant.NEUTRAL} />}
        </Space>
      ),
    },
    {
      title: 'Inside',
      key: 'parent',
      render: (_, s) =>
        folderTrail(folders.data, s?.parent_id)
          .map((f) => f.name)
          .join(' / ') || 'Top level',
    },
    {
      title: 'Description',
      dataIndex: 'description',
      key: 'description',
      render: (v: string | null) => v ?? '—',
    },
    { title: 'Credentials', dataIndex: 'account_count', key: 'account_count', width: 100 },
    { title: 'Members', dataIndex: 'member_count', key: 'member_count', width: 100 },
    {
      title: 'Your permissions',
      key: 'my_permissions',
      render: (_, s) =>
        s?.my_permissions?.length ? (
          <Space size={4} wrap>
            {s.my_permissions.map((p) => (
              <StatusTag key={p} label={p} variant={StatusVariant.OUTLINE} />
            ))}
          </Space>
        ) : (
          <Typography.Text type="secondary">none</Typography.Text>
        ),
    },
    ...(canManage
      ? [{ title: 'Health', key: 'health', width: 150, render: (_: unknown, s: Safe) => <SafeHealthTag state={s?.health} /> }]
      : []),
    {
      title: '',
      key: 'actions',
      width: 210,
      render: (_, s) => (
        <Space>
          <Button variant="admin" size="small" onClick={() => onMembers(s)}>
            {canManage || s?.my_permissions?.includes(SafePermission.MANAGE_MEMBERS) ? 'Members' : 'Open'}
          </Button>
          {canManage && !s.personal && (
            <Button variant="admin" size="small" onClick={() => onEdit(s)}>
              Edit
            </Button>
          )}
          {canManage && !s.personal && (
            <Button variant="admin" size="small" onClick={() => onMove(s)}>
              Move
            </Button>
          )}
        </Space>
      ),
    },
  ];

  return (
    <DataTable<Safe>
      rowKey="id"
      {...tableStateProps(query, "Couldn't load folders")}
      dataSource={query?.data?.data}
      pagination={pagination}
      columns={columns}
    />
  );
}

export default SafesTable;
