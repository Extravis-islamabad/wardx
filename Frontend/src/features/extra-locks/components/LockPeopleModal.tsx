import { Modal, Popconfirm, Select } from 'antd';
import { useEffect, useState } from 'react';
import { Box, Button, FormField, ModalFooter, ModalTitle, Text } from '@/components';
import { useAuth } from '@/context/AuthContext';
import { useAddLockMember, useLockPeople, useRemoveLockMember } from '@/features/extra-locks/hooks';
import type { ExtraLock } from '@/services/extra-locks-services';
import { notify } from '@/utils/notify';
import { LockPasswordInput } from './LockPasswordInput';

/** Who can open a lock. Only somebody who can open it lets others in. */
export function LockPeopleModal({ lock, onClose }: { lock: ExtraLock | null; onClose: () => void }) {
  const { user } = useAuth();
  const people = useLockPeople(!!lock);
  const { mutateAsync: add, isPending } = useAddLockMember();
  const { mutateAsync: remove } = useRemoveLockMember();
  const [chosen, setChosen] = useState<string | null>(null);
  const [password, setPassword] = useState('');
  const id = lock?.id;
  const inside = !!lock?.members.some((m) => m.id === user?.id);

  useEffect(() => {
    setChosen(null);
    setPassword('');
  }, [id]);

  const letIn = async () => {
    if (!lock || !chosen) return;
    try {
      await add({ id: lock.id, userId: chosen, password });
      notify.success('They can open it now');
      setChosen(null);
      setPassword('');
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  const takeOut = async (userId: string) => {
    if (!lock) return;
    try {
      await remove({ id: lock.id, userId });
      notify.success('They can no longer open it');
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  return (
    <Modal
      open={!!lock}
      title={<ModalTitle>{`Who can open ${lock?.name ?? ''}`}</ModalTitle>}
      onCancel={onClose}
      footer={null}
      destroyOnHidden
    >
      <Box className="border-0 px-2">
        <ul className="m-0 mb-4 list-none p-0">
          {lock?.members.map((m) => (
            <li key={m.id} className="flex items-center justify-between gap-2 py-1">
              <span>{m.full_name ? `${m.full_name} (${m.username})` : m.username}</span>
              <Popconfirm
                title={`Take ${m.username} out?`}
                description="Change the passwords they have seen."
                okText="Take out"
                onConfirm={() => takeOut(m.id)}
              >
                <Button variant="admin" size="small">
                  Take out
                </Button>
              </Popconfirm>
            </li>
          ))}
        </ul>
        {inside ? (
          <>
            <FormField
              label="Let somebody in"
              htmlFor="lock-person"
              hint="Only people who have set a lock password on their Security page are listed"
            >
              <Select
                id="lock-person"
                className="w-full"
                showSearch
                optionFilterProp="label"
                loading={people.isLoading}
                value={chosen}
                onChange={setChosen}
                options={people.data
                  ?.filter((p) => !lock?.members.some((m) => m.id === p.id))
                  .map((p) => ({ value: p.id, label: p.full_name ? `${p.full_name} (${p.username})` : p.username }))}
              />
            </FormField>
            <FormField label="Your lock password" htmlFor="lock-person-password">
              <LockPasswordInput
                id="lock-person-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </FormField>
          </>
        ) : (
          <Text variant="caption">Only the people of this lock can let others in.</Text>
        )}
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            Close
          </Button>
          {inside && (
            <Button
              variant="primary"
              size="small"
              disabled={!chosen || !password}
              loading={isPending}
              onClick={() => void letIn()}
            >
              Let in
            </Button>
          )}
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default LockPeopleModal;
