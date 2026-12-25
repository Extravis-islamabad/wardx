import { Skeleton } from 'antd';
import { useState } from 'react';
import { Button, ConfirmModal, ErrorState, PageShell, SectionCard, StatusTag, Text } from '@/components';
import { StatusVariant } from '@/constants/enums/status';
import { useEncryptionKeys, useMasterKey, useRotateKey } from '@/features/identity/hooks';
import type { KeyPurpose, KeyStatus } from '@/services/identity-services';
import { fmtTime } from '@/utils/format';
import { notify } from '@/utils/notify';

const PURPOSES: Record<KeyPurpose, { title: string; protects: string; after: string }> = {
  vault: {
    title: 'Vault key',
    protects: 'Passwords, SSH keys and every other secret.',
    after: 'Secrets move to the new version by themselves within minutes and can be used all the while.',
  },
  files: {
    title: 'Recordings key',
    protects: 'Session recordings.',
    after: 'New recordings use the new version. Older ones keep theirs and still play.',
  },
  audit: {
    title: 'Audit key',
    protects: 'The chain that shows whether the activity log was changed.',
    after: 'New events use the new version. Older ones are still checked with theirs.',
  },
};

const progressOf = (k: KeyStatus) => {
  if (k.waiting) return { label: `${k.waiting} secrets still to move`, variant: StatusVariant.WARNING };
  if (k.master_waiting) return { label: 'master key being replaced', variant: StatusVariant.WARNING };
  if (k.version === null) return { label: 'made when first needed', variant: StatusVariant.NEUTRAL };
  return { label: 'up to date', variant: StatusVariant.SUCCESS };
};

/** The company's encryption keys and their versions. */
export default function EncryptionKeys() {
  const keys = useEncryptionKeys();
  const master = useMasterKey().data;
  const rotate = useRotateKey();
  const [asking, setAsking] = useState<KeyPurpose | null>(null);

  const confirm = async () => {
    if (!asking) return;
    try {
      await rotate.mutateAsync(asking);
      notify.success('A new version is in use');
      setAsking(null);
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  return (
    <PageShell
      title="Encryption keys"
      description="What your company's data is locked with. Start a new version now and then, for example once a year."
    >
      {keys.isError && <ErrorState error={keys.error} onRetry={() => void keys.refetch()} />}
      {keys.isLoading && <Skeleton active />}
      <div className="grid gap-4 lg:grid-cols-3">
        {keys.data?.map((k) => (
          <SectionCard key={k.purpose} title={PURPOSES[k.purpose].title} extra={<StatusTag {...progressOf(k)} />}>
            <Text variant="caption" className="mb-3">
              {PURPOSES[k.purpose].protects}
            </Text>
            <div className="mb-3">
              {k.version === null ? (
                'No version yet'
              ) : (
                <>
                  Version {k.version}, since {fmtTime(k.created_at)}
                  {k.older_versions > 0 && ` · ${k.older_versions} older kept`}
                </>
              )}
            </div>
            <Button variant="admin" size="small" disabled={k.version === null} onClick={() => setAsking(k.purpose)}>
              Start a new version
            </Button>
          </SectionCard>
        ))}
      </div>
      {master && (
        <SectionCard
          className="mt-4"
          title="Master key"
          extra={
            <StatusTag
              label={master.problem ? 'cannot be used' : 'working'}
              variant={master.problem ? StatusVariant.DANGER : StatusVariant.SUCCESS}
            />
          }
        >
          <Text variant="caption">
            Locks the keys above. It is kept{' '}
            {master.in_hsm
              ? 'in a hardware security module, which it never leaves.'
              : "in the server's configuration. It can be moved into a hardware security module."}
          </Text>
          {master.fips && (
            <div className="mt-2 text-xs">
              FIPS mode is on: all encryption on this server is done by a FIPS 140-3 validated module.
            </div>
          )}
          {master.problem && <div className="mt-2">{master.problem}</div>}
        </SectionCard>
      )}
      <Text variant="caption" className="mt-4">
        If a key may have leaked, a new version is not enough: change the passwords themselves too.
      </Text>
      <ConfirmModal
        open={asking !== null}
        title={`Start a new version of the ${asking ? PURPOSES[asking].title.toLowerCase() : 'key'}?`}
        description={asking ? PURPOSES[asking].after : undefined}
        confirmLabel="Start"
        onCancel={() => setAsking(null)}
        onConfirm={confirm}
      />
    </PageShell>
  );
}
