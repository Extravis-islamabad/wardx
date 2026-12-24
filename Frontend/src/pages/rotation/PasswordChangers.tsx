import { PlusOutlined } from '@ant-design/icons';
import { Space, Tag, type TableProps } from 'antd';
import { useState } from 'react';
import { Button, ConfirmModal, DataTable, PageShell } from '@/components';
import { ChangerFormModal } from '@/features/changers/components/ChangerFormModal';
import { useChangers, useDeleteChanger } from '@/features/changers/hooks';
import { tableStateProps } from '@/lib/tableStateProps';
import type { PasswordChanger } from '@/services/inventory-services';
import { notify } from '@/utils/notify';

/** Scripts for systems PAMX has no built-in password changer for. */
export default function PasswordChangers() {
  const changers = useChangers();
  const [editing, setEditing] = useState<{ changer: PasswordChanger | null } | null>(null);
  const [deleting, setDeleting] = useState<PasswordChanger | null>(null);
  const { mutateAsync: remove } = useDeleteChanger();

  const columns: TableProps<PasswordChanger>['columns'] = [
    {
      title: 'Password changer',
      key: 'name',
      render: (_, c) => (
        <>
          <div>{c.name}</div>
          {c.description && <div className="text-xs opacity-65">{c.description}</div>}
        </>
      ),
    },
    {
      title: 'Can do',
      key: 'can',
      width: 320,
      render: (_, c) => (
        <Space size={4} wrap>
          {c.script.change.length > 0 && <Tag>Own password</Tag>}
          {c.script.reset.length > 0 && <Tag>Reset by another</Tag>}
          {c.script.save.length > 0 && <Tag>Saves</Tag>}
          {c.script.accounts && <Tag>Lists accounts</Tag>}
        </Space>
      ),
    },
    { title: 'Targets', dataIndex: 'target_count', key: 'target_count', width: 90 },
    {
      title: '',
      key: 'actions',
      width: 230,
      render: (_, c) => (
        <Space size={4}>
          <Button variant="admin" size="small" onClick={() => setEditing({ changer: c })}>
            Edit
          </Button>
          <Button
            variant="admin"
            size="small"
            onClick={() => setEditing({ changer: { ...c, id: '', name: `${c.name} copy`, target_count: 0 } })}
          >
            Copy
          </Button>
          <Button variant="admin" size="small" disabled={c.target_count > 0} onClick={() => setDeleting(c)}>
            Delete
          </Button>
        </Space>
      ),
    },
  ];

  return (
    <PageShell
      title="Password changers"
      description="For systems PAMX does not know: write what it types to change a password. Pick one on a target with the platform Other."
      actions={
        <Button variant="primary" icon={<PlusOutlined />} onClick={() => setEditing({ changer: null })}>
          New password changer
        </Button>
      }
    >
      <DataTable<PasswordChanger>
        rowKey="id"
        {...tableStateProps(changers, "Couldn't load password changers")}
        dataSource={changers.data}
        pagination={false}
        columns={columns}
      />
      <ChangerFormModal open={editing !== null} changer={editing?.changer ?? null} onClose={() => setEditing(null)} />
      <ConfirmModal
        open={deleting !== null}
        danger
        title={`Delete the password changer ${deleting?.name ?? ''}?`}
        description="No target uses it. This cannot be undone."
        confirmLabel="Delete changer"
        onCancel={() => setDeleting(null)}
        onConfirm={async () => {
          if (!deleting) return;
          try {
            await remove(deleting.id);
            notify.success('Password changer deleted');
            setDeleting(null);
          } catch {
            // apiClient's interceptor already toasted the failure.
          }
        }}
      />
    </PageShell>
  );
}
