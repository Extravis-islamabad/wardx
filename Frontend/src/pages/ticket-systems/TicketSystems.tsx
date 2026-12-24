import { PlusOutlined } from '@ant-design/icons';
import { useState } from 'react';
import { Button, ConfirmModal, PageShell } from '@/components';
import { TicketLookupModal, TicketSystemFormModal, TicketSystemsTable } from '@/features/ticket-systems/components';
import { useDeleteTicketSystem, useTicketSystems } from '@/features/ticket-systems/hooks';
import type { TicketSystem } from '@/services/ticket-systems-services';
import { notify } from '@/utils/notify';

/** Where PAMX looks up the tickets people give when they ask for access. */
export default function TicketSystems() {
  const systems = useTicketSystems();
  const [editing, setEditing] = useState<{ item: TicketSystem | null } | null>(null);
  const [asking, setAsking] = useState<TicketSystem | null>(null);
  const [removing, setRemoving] = useState<TicketSystem | null>(null);
  const { mutateAsync: remove } = useDeleteTicketSystem();

  return (
    <PageShell
      title="Ticket systems"
      description="Look up tickets before access is asked for. Choose the system in a folder's approval policy."
      actions={
        <Button variant="primary" icon={<PlusOutlined />} onClick={() => setEditing({ item: null })}>
          New ticket system
        </Button>
      }
    >
      <TicketSystemsTable
        query={systems}
        onLookUp={setAsking}
        onEdit={(item) => setEditing({ item })}
        onDelete={setRemoving}
      />
      <TicketSystemFormModal
        open={editing !== null}
        system={editing?.item ?? null}
        onClose={() => setEditing(null)}
      />
      <TicketLookupModal system={asking} onClose={() => setAsking(null)} />
      <ConfirmModal
        open={removing !== null}
        danger
        title={`Remove ${removing?.name ?? ''}?`}
        description="Notes it still had to write on tickets are dropped."
        confirmLabel="Remove system"
        onCancel={() => setRemoving(null)}
        onConfirm={async () => {
          if (!removing) return;
          try {
            await remove(removing.id);
            notify.success('Ticket system removed');
            setRemoving(null);
          } catch {
            // apiClient's interceptor already toasted the failure.
          }
        }}
      />
    </PageShell>
  );
}
