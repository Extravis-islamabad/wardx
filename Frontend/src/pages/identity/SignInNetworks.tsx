import { PlusOutlined } from '@ant-design/icons';
import { useState } from 'react';
import { Button, ConfirmModal, PageShell } from '@/components';
import { NetworkFormModal, NetworksTable } from '@/features/identity/components';
import { useDeleteNetwork, useNetworks, useRoles } from '@/features/identity/hooks';
import type { SignInNetwork } from '@/services/identity-services';
import { notify } from '@/utils/notify';

/** Where people may sign in from. */
export default function SignInNetworks() {
  const networks = useNetworks();
  const roles = useRoles();
  const [editing, setEditing] = useState<{ network: SignInNetwork | null } | null>(null);
  const [deleting, setDeleting] = useState<SignInNetwork | null>(null);
  const { mutateAsync: remove } = useDeleteNetwork();

  return (
    <PageShell
      title="Sign-in networks"
      description="Roles and people listed here can use PAMX only from these addresses. Everyone else can sign in from anywhere."
      actions={
        <Button variant="primary" icon={<PlusOutlined />} onClick={() => setEditing({ network: null })}>
          New network
        </Button>
      }
    >
      <NetworksTable
        query={networks}
        roles={roles.data}
        onEdit={(network) => setEditing({ network })}
        onDelete={setDeleting}
      />
      <NetworkFormModal
        open={editing !== null}
        network={editing?.network ?? null}
        roles={roles.data}
        yourAddress={networks.data?.your_address ?? null}
        onClose={() => setEditing(null)}
      />
      <ConfirmModal
        open={deleting !== null}
        danger
        title={`Remove the network ${deleting?.name ?? ''}?`}
        description="Anyone no other network covers will be able to sign in from anywhere."
        confirmLabel="Remove network"
        onCancel={() => setDeleting(null)}
        onConfirm={async () => {
          if (!deleting) return;
          try {
            await remove(deleting.id);
            notify.success('Network removed');
            setDeleting(null);
          } catch {
            // apiClient's interceptor already toasted the failure.
          }
        }}
      />
    </PageShell>
  );
}
