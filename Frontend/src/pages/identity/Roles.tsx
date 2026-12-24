import { PlusOutlined } from '@ant-design/icons';
import { useState } from 'react';
import { Button, ConfirmModal, PageShell } from '@/components';
import { RoleFormModal, RolesTable } from '@/features/identity/components';
import { useDeleteRole, useRoles } from '@/features/identity/hooks';
import type { RoleInfo } from '@/services/identity-services';
import { notify } from '@/utils/notify';

/** Who may open which module, and which parts of it. */
export default function Roles() {
  const roles = useRoles();
  const [editing, setEditing] = useState<{ role: RoleInfo | null } | null>(null);
  const [deleting, setDeleting] = useState<RoleInfo | null>(null);
  const { mutateAsync: removeRole } = useDeleteRole();

  return (
    <PageShell
      title="Roles and rights"
      description="A role decides which modules a person sees. Folders decide which credentials they reach."
      actions={
        <Button variant="primary" icon={<PlusOutlined />} onClick={() => setEditing({ role: null })}>
          New role
        </Button>
      }
    >
      <RolesTable
        query={roles}
        onCopy={(role) => setEditing({ role })}
        onEdit={(role) => setEditing({ role })}
        onDelete={setDeleting}
      />
      <RoleFormModal open={editing !== null} role={editing?.role ?? null} onClose={() => setEditing(null)} />
      <ConfirmModal
        open={deleting !== null}
        danger
        title={`Delete the role ${deleting?.name ?? ''}?`}
        description="Nobody holds it. This cannot be undone."
        confirmLabel="Delete role"
        onCancel={() => setDeleting(null)}
        onConfirm={async () => {
          if (!deleting?.id) return;
          try {
            await removeRole(deleting.id);
            notify.success('Role deleted');
            setDeleting(null);
          } catch {
            // apiClient's interceptor already toasted the failure.
          }
        }}
      />
    </PageShell>
  );
}
