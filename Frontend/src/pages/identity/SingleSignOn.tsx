import { PlusOutlined } from '@ant-design/icons';
import { useState } from 'react';
import { Button, ConfirmModal, PageShell } from '@/components';
import { SsoProviderFormModal, SsoProvidersTable } from '@/features/identity/components';
import { useDeleteSsoProvider, useSsoProviders, useTestSsoProvider } from '@/features/identity/hooks';
import type { SsoProvider } from '@/services/identity-services';
import { notify } from '@/utils/notify';

/** Identity providers people sign in through instead of with a password here. */
export default function SingleSignOn() {
  const providers = useSsoProviders();
  const [editing, setEditing] = useState<{ item: SsoProvider | null } | null>(null);
  const [removing, setRemoving] = useState<SsoProvider | null>(null);
  const { mutateAsync: remove } = useDeleteSsoProvider();
  const test = useTestSsoProvider();

  const onTest = async (provider: SsoProvider) => {
    try {
      notify.success(await test.mutateAsync(provider.id));
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  return (
    <PageShell
      title="Single sign-on"
      description="People sign in with their company account, through OpenID Connect or SAML. PAMX passwords keep working beside it."
      actions={
        <Button variant="primary" icon={<PlusOutlined />} onClick={() => setEditing({ item: null })}>
          New provider
        </Button>
      }
    >
      <SsoProvidersTable
        query={providers}
        testing={test.isPending ? (test.variables ?? null) : null}
        onTest={onTest}
        onEdit={(item) => setEditing({ item })}
        onDelete={setRemoving}
      />
      <SsoProviderFormModal
        open={editing !== null}
        provider={editing?.item ?? null}
        onClose={() => setEditing(null)}
      />
      <ConfirmModal
        open={removing !== null}
        danger
        title={`Remove ${removing?.name ?? ''}?`}
        description={`${removing?.people ?? 0} people sign in through it. Those without a PAMX password can no longer sign in; their users stay.`}
        confirmLabel="Remove provider"
        onCancel={() => setRemoving(null)}
        onConfirm={async () => {
          if (!removing) return;
          try {
            await remove(removing.id);
            notify.success('Provider removed');
            setRemoving(null);
          } catch {
            // apiClient's interceptor already toasted the failure.
          }
        }}
      />
    </PageShell>
  );
}
