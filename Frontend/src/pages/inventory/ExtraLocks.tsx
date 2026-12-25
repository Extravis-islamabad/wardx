import { PlusOutlined } from '@ant-design/icons';
import { Alert } from 'antd';
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Button, ConfirmModal, PageShell } from '@/components';
import { ROUTES } from '@/constants/enums/routes';
import { LockPeopleModal, LocksTable, NewLockModal } from '@/features/extra-locks/components';
import { useDeleteLock, useExtraLocks, useHasLockPassword } from '@/features/extra-locks/hooks';
import type { ExtraLock } from '@/services/extra-locks-services';
import { notify } from '@/utils/notify';

/** Locks for the few credentials that not even PAMX or an administrator may open. */
export default function ExtraLocks() {
  const locks = useExtraLocks();
  const password = useHasLockPassword();
  const [making, setMaking] = useState(false);
  const [peopleOf, setPeopleOf] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<ExtraLock | null>(null);
  const { mutateAsync: remove } = useDeleteLock();

  return (
    <PageShell
      title="Extra locks"
      description="For your most sensitive credentials. One with an extra lock opens only with the lock password of one of its people: administrators and PAMX itself cannot read it."
      actions={
        <Button
          variant="primary"
          icon={<PlusOutlined />}
          disabled={!password.data}
          onClick={() => setMaking(true)}
        >
          New lock
        </Button>
      }
    >
      {password.data === false && (
        <Alert
          className="!mb-3"
          type="info"
          showIcon
          title={
            <>
              First <Link to={ROUTES.SECURITY}>set your lock password</Link> on the Security page.
            </>
          }
        />
      )}
      <LocksTable query={locks} onPeople={(k) => setPeopleOf(k.id)} onDelete={setDeleting} />
      <NewLockModal open={making} onClose={() => setMaking(false)} />
      <LockPeopleModal lock={locks.data?.find((k) => k.id === peopleOf) ?? null} onClose={() => setPeopleOf(null)} />
      <ConfirmModal
        open={deleting !== null}
        danger
        title={`Delete the lock ${deleting?.name ?? ''}?`}
        confirmLabel="Delete lock"
        onCancel={() => setDeleting(null)}
        onConfirm={async () => {
          if (!deleting) return;
          try {
            await remove(deleting.id);
            notify.success('Lock deleted');
            setDeleting(null);
          } catch {
            // apiClient's interceptor already toasted the failure.
          }
        }}
      />
    </PageShell>
  );
}
