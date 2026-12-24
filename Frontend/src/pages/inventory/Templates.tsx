import { PlusOutlined } from '@ant-design/icons';
import { useState } from 'react';
import { Button, ConfirmModal, PageShell } from '@/components';
import { TemplateFormModal, TemplatesTable } from '@/features/templates/components';
import { useDeleteTemplate, useTemplates } from '@/features/templates/hooks';
import type { SecretTemplate } from '@/services/inventory-services';
import { notify } from '@/utils/notify';

/** Which fields each kind of account has. */
export default function Templates() {
  const templates = useTemplates();
  const [editing, setEditing] = useState<{ template: SecretTemplate | null } | null>(null);
  const [deleting, setDeleting] = useState<SecretTemplate | null>(null);
  const { mutateAsync: remove } = useDeleteTemplate();

  return (
    <PageShell
      title="Credential types"
      description="What a credential asks for besides its user name and password, by kind of credential."
      actions={
        <Button variant="primary" icon={<PlusOutlined />} onClick={() => setEditing({ template: null })}>
          New template
        </Button>
      }
    >
      <TemplatesTable query={templates} onEdit={(template) => setEditing({ template })} onDelete={setDeleting} />
      <TemplateFormModal
        open={editing !== null}
        template={editing?.template ?? null}
        onClose={() => setEditing(null)}
      />
      <ConfirmModal
        open={deleting !== null}
        danger
        title={`Delete the template ${deleting?.name ?? ''}?`}
        description="No credential uses it. This cannot be undone."
        confirmLabel="Delete template"
        onCancel={() => setDeleting(null)}
        onConfirm={async () => {
          if (!deleting) return;
          try {
            await remove(deleting.id);
            notify.success('Template deleted');
            setDeleting(null);
          } catch {
            // apiClient's interceptor already toasted the failure.
          }
        }}
      />
    </PageShell>
  );
}
