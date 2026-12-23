import { TeamOutlined, UserOutlined } from '@ant-design/icons';
import { Space, Tag, type TableProps } from 'antd';
import { Button, DataTable } from '@/components';
import type { useNetworks } from '@/features/identity/hooks';
import { tableStateProps } from '@/lib/tableStateProps';
import type { RoleInfo, SignInNetwork } from '@/services/identity-services';

interface NetworksTableProps {
  query: ReturnType<typeof useNetworks>;
  roles: RoleInfo[] | undefined;
  onEdit: (network: SignInNetwork) => void;
  onDelete: (network: SignInNetwork) => void;
}

export function NetworksTable({ query, roles, onEdit, onDelete }: NetworksTableProps) {
  const covered = (n: SignInNetwork) =>
    roles?.filter((r) => (r.key ? n.roles.includes(r.key) : !!r.id && n.custom_roles.includes(r.id))) ?? [];

  const columns: TableProps<SignInNetwork>['columns'] = [
    {
      title: 'Network',
      key: 'name',
      render: (_, n) => (
        <>
          <div>{n.name}</div>
          {n.description && <div className="text-xs opacity-65">{n.description}</div>}
        </>
      ),
    },
    {
      title: 'Addresses',
      key: 'cidrs',
      render: (_, n) => (
        <Space size={4} wrap>
          {n.cidrs.map((c) => (
            <Tag key={c} className="font-mono">
              {c}
            </Tag>
          ))}
        </Space>
      ),
    },
    {
      title: 'For',
      key: 'people',
      render: (_, n) => (
        <Space size={4} wrap>
          {covered(n).map((r) => (
            <Tag key={r.id ?? r.key} icon={<TeamOutlined aria-label="role" />}>
              {r.name}
            </Tag>
          ))}
          {n.users.map((u) => (
            <Tag key={u.id} icon={<UserOutlined aria-label="person" />}>
              {u.username}
            </Tag>
          ))}
        </Space>
      ),
    },
    {
      title: '',
      key: 'actions',
      width: 150,
      render: (_, n) => (
        <Space size={4}>
          <Button variant="admin" size="small" onClick={() => onEdit(n)}>
            Edit
          </Button>
          <Button variant="admin" size="small" onClick={() => onDelete(n)}>
            Remove
          </Button>
        </Space>
      ),
    },
  ];
  return (
    <DataTable<SignInNetwork>
      rowKey="id"
      {...tableStateProps(query, "Couldn't load sign-in networks")}
      dataSource={query.data?.networks}
      pagination={false}
      columns={columns}
    />
  );
}

export default NetworksTable;
