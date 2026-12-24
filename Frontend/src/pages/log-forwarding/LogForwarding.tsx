import { PlusOutlined } from '@ant-design/icons';
import { useState } from 'react';
import { Button, ConfirmModal, PageShell } from '@/components';
import { LogReceiverFormModal, LogReceiversTable } from '@/features/log-forwarding/components';
import { useDeleteLogReceiver, useLogReceivers } from '@/features/log-forwarding/hooks';
import type { LogReceiver } from '@/services/log-receivers-services';
import { notify } from '@/utils/notify';

/** SIEMs and log servers that get the audit trail as it grows. */
export default function LogForwarding() {
  const receivers = useLogReceivers();
  const [editing, setEditing] = useState<{ item: LogReceiver | null } | null>(null);
  const [removing, setRemoving] = useState<LogReceiver | null>(null);
  const { mutateAsync: remove } = useDeleteLogReceiver();

  return (
    <PageShell
      title="Log forwarding"
      description="The activity log goes to your SIEM or log server within seconds. What it misses while it is away is sent afterwards."
      actions={
        <Button variant="primary" icon={<PlusOutlined />} onClick={() => setEditing({ item: null })}>
          New log server
        </Button>
      }
    >
      <LogReceiversTable query={receivers} onEdit={(item) => setEditing({ item })} onDelete={setRemoving} />
      <LogReceiverFormModal
        open={editing !== null}
        receiver={editing?.item ?? null}
        onClose={() => setEditing(null)}
      />
      <ConfirmModal
        open={removing !== null}
        danger
        title={`Remove ${removing?.name ?? ''}?`}
        description="Nothing more is sent there. The activity log in PAMX stays as it is."
        confirmLabel="Remove log server"
        onCancel={() => setRemoving(null)}
        onConfirm={async () => {
          if (!removing) return;
          try {
            await remove(removing.id);
            notify.success('Log server removed');
            setRemoving(null);
          } catch {
            // apiClient's interceptor already toasted the failure.
          }
        }}
      />
    </PageShell>
  );
}
