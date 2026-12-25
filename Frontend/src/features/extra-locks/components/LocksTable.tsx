import { UserOutlined } from '@ant-design/icons';
import { Space, Tag, type TableProps } from 'antd';
import { Button, DataTable } from '@/components';
import type { useExtraLocks } from '@/features/extra-locks/hooks';
import { tableStateProps } from '@/lib/tableStateProps';
import type { ExtraLock } from '@/services/extra-locks-services';

interface LocksTableProps {
  query: ReturnType<typeof useExtraLocks>;
  onPeople: (lock: ExtraLock) => void;
  onDelete: (lock: ExtraLock) => void;
}

export function LocksTable({ query, onPeople, onDelete }: LocksTableProps) {
  const columns: TableProps<ExtraLock>['columns'] = [
    {
      title: 'Lock',
      key: 'name',
      render: (_, k) => (
        <>
          <div>{k.name}</div>
          {k.description && <div className="text-xs opacity-65">{k.description}</div>}
        </>
      ),
    },
    {
      title: 'Who can open it',
      key: 'members',
      render: (_, k) => (
        <Space size={4} wrap>
          {k.members.map((m) => (
            <Tag key={m.id} icon={<UserOutlined aria-label="person" />}>
              {m.username}
            </Tag>
          ))}
          {k.members.length === 0 && 'Nobody'}
        </Space>
      ),
    },
    { title: 'Credentials', dataIndex: 'credentials', key: 'credentials', width: 120 },
    {
      title: '',
      key: 'actions',
      width: 160,
      render: (_, k) => (
        <Space size={4}>
          <Button variant="admin" size="small" onClick={() => onPeople(k)}>
            People
          </Button>
          <Button variant="admin" size="small" disabled={k.credentials > 0} onClick={() => onDelete(k)}>
            Delete
          </Button>
        </Space>
      ),
    },
  ];
  return (
    <DataTable<ExtraLock>
      rowKey="id"
      {...tableStateProps(query, "Couldn't load extra locks")}
      dataSource={query.data}
      pagination={false}
      columns={columns}
      scroll={{ x: 'max-content' }}
    />
  );
}

export default LocksTable;
