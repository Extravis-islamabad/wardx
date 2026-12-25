import { Alert, Modal, Popconfirm, Select } from 'antd';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Box, Button, FormField, ModalFooter, ModalTitle } from '@/components';
import { ROUTES } from '@/constants/enums/routes';
import { useAuth } from '@/context/AuthContext';
import { useExtraLocks, useLockAccount, useUnlockAccount } from '@/features/extra-locks/hooks';
import type { Account } from '@/services/inventory-services';
import { notify } from '@/utils/notify';
import { LockPasswordInput } from './LockPasswordInput';

/** Puts an extra lock on a credential, or takes it off. */
export function AccountLockModal({ account, onClose }: { account: Account | null; onClose: () => void }) {
  const { user } = useAuth();
  const locks = useExtraLocks(!!account);
  const { mutateAsync: putOn, isPending: putting } = useLockAccount();
  const { mutateAsync: takeOff, isPending: taking } = useUnlockAccount();
  const [lockId, setLockId] = useState<string | null>(null);
  const [password, setPassword] = useState('');
  const mine = locks.data?.filter((k) => k.members.some((m) => m.id === user?.id)) ?? [];
  const on = account?.extra_lock ?? null;

  useEffect(() => {
    setLockId(null);
    setPassword('');
  }, [account]);

  const run = async (change: () => Promise<void>, done: string) => {
    try {
      await change();
      notify.success(done);
      onClose();
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  const save = () => {
    if (!account) return;
    if (on) void run(() => takeOff({ accountId: account.id, how: { password } }), 'The extra lock is off');
    else if (lockId) void run(() => putOn({ accountId: account.id, lockId, password }), 'The extra lock is on');
  };

  return (
    <Modal
      open={!!account}
      title={<ModalTitle>{`Extra lock of ${account?.username}@${account?.target?.name}`}</ModalTitle>}
      onCancel={onClose}
      footer={null}
      destroyOnHidden
    >
      <Box className="border-0 px-2">
        {on ? (
          <p className="mb-3">
            It is under the lock <strong>{on}</strong>.
          </p>
        ) : (
          <>
            <Alert
              className="!mb-3"
              type="info"
              showIcon
              title="Only the people of the lock can open it then, with their lock password."
              description="PAMX itself cannot: no sessions, no password changes, no applications, no emergency access. Older versions of the password are deleted."
            />
            <FormField
              label="Lock"
              htmlFor="account-lock"
              required
              hint={
                locks.isSuccess && mine.length === 0 ? (
                  <>
                    You cannot open any lock yet. <Link to={ROUTES.EXTRA_LOCKS}>Make one</Link>
                  </>
                ) : undefined
              }
            >
              <Select
                id="account-lock"
                className="w-full"
                loading={locks.isLoading}
                value={lockId}
                onChange={setLockId}
                options={mine.map((k) => ({ value: k.id, label: k.name }))}
              />
            </FormField>
          </>
        )}
        <FormField label="Your lock password" htmlFor="account-lock-password" required>
          <LockPasswordInput
            id="account-lock-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            onPressEnter={save}
          />
        </FormField>
        <ModalFooter>
          {on && account && (
            <Popconfirm
              title="Take the lock off without its password?"
              description="The stored password is deleted for good. Store the current one again afterwards."
              okText="Delete the password"
              okButtonProps={{ danger: true }}
              onConfirm={() =>
                run(() => takeOff({ accountId: account.id, how: { discard: true } }), 'Lock off. Store the password again')
              }
            >
              <Button variant="danger" size="small">
                Nobody knows the password
              </Button>
            </Popconfirm>
          )}
          <Button variant="admin" size="small" onClick={onClose}>
            Cancel
          </Button>
          <Button
            variant="primary"
            size="small"
            disabled={!password || (!on && !lockId)}
            loading={putting || taking}
            onClick={save}
          >
            {on ? 'Take off' : 'Put on'}
          </Button>
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default AccountLockModal;
