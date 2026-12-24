import { Alert, Checkbox, Modal, Select } from 'antd';
import { useState } from 'react';
import { Box, Button, FormField, ModalFooter, ModalTitle, Text } from '@/components';
import { WINDOWS } from '@/constants/enums/inventory';
import { useAccounts, useTargets } from '@/features/inventory/hooks';
import { USE_LABEL } from '@/features/rotation/constants';
import { useChangeDependencies, useDependencies, useFindUses } from '@/features/rotation/hooks';
import type { Account } from '@/services/inventory-services';
import type { Use } from '@/services/rotation-services';
import { notify } from '@/utils/notify';

const keyOf = (u: Use) => `${u.kind}:${u.name}`;

/** Look on a Windows computer for what runs as the account, and choose what to update. */
export function AddDependenciesModal({ account, onClose }: { account: Account; onClose: () => void }) {
  const local = account.target.platform === WINDOWS;
  const [targetId, setTargetId] = useState<string | null>(local ? account.target.id : null);
  const [viaId, setViaId] = useState<string | null>(null);
  const [chosen, setChosen] = useState<string[]>([]);
  const [restart, setRestart] = useState(true);
  const targets = useTargets({ page: 1, page_size: 200, platform: WINDOWS }, { enabled: !local });
  const admins = useAccounts({ page: 1, page_size: 200, target_id: targetId ?? '' }, { enabled: !!targetId });
  const known = useDependencies(account.id);
  const find = useFindUses(account.id);
  const { add } = useChangeDependencies(account.id);

  const registered = new Set(known.data?.filter((d) => d.target_id === targetId).map(keyOf));
  const fresh = find.data?.found.filter((u) => !registered.has(keyOf(u))) ?? [];

  const look = async () => {
    if (!targetId || !viaId) return;
    try {
      const { found } = await find.mutateAsync({ target_id: targetId, via_account_id: viaId });
      setChosen(found.map(keyOf).filter((k) => !registered.has(k)));
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  const save = async () => {
    if (!targetId || !viaId) return;
    try {
      await add.mutateAsync({
        target_id: targetId,
        via_account_id: viaId,
        uses: fresh.filter((u) => chosen.includes(keyOf(u))),
        restart,
      });
      notify.success('They get the new password after every change');
      onClose();
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  return (
    <Modal open title={<ModalTitle>{`What runs as ${account.username}`}</ModalTitle>} onCancel={onClose} footer={null}>
      <Box className="px-2 border-0">
        <Text variant="caption" className="mb-3">
          PAMX signs in to the computer and looks for services, scheduled tasks and IIS application pools that run as
          this account. Nothing is changed there.
        </Text>
        {!local && (
          <FormField label="Windows computer" htmlFor="dep-target">
            <Select
              id="dep-target"
              className="w-full"
              showSearch={{ optionFilterProp: 'label' }}
              loading={targets.isLoading}
              value={targetId}
              onChange={(id: string) => {
                setTargetId(id);
                setViaId(null);
                find.reset();
              }}
              options={targets.data?.data.map((t) => ({ value: t.id, label: `${t.name} (${t.address})` }))}
            />
          </FormField>
        )}
        <FormField label="Sign in there as" htmlFor="dep-via" hint="An administrator credential of that computer">
          <Select
            id="dep-via"
            className="w-full"
            showSearch={{ optionFilterProp: 'label' }}
            disabled={!targetId}
            loading={admins.isLoading && !!targetId}
            value={viaId}
            onChange={(id: string) => {
              setViaId(id);
              find.reset();
            }}
            options={admins.data?.data
              .filter((a) => a.has_secret && a.secret_type === 'password')
              .map((a) => ({ value: a.id, label: a.username }))}
          />
        </FormField>
        {find.data && find.data.unread.length > 0 && (
          <Alert className="!mb-3" type="warning" showIcon title={`Could not read: ${find.data.unread.join(', ')}`} />
        )}
        {find.data && fresh.length === 0 && (
          <Alert
            className="!mb-3"
            type="info"
            showIcon
            title={find.data.found.length ? 'Everything found is already added.' : 'Nothing there runs as this account.'}
          />
        )}
        {fresh.length > 0 && (
          <>
            <Checkbox.Group className="!mb-3 !flex !flex-col gap-1" value={chosen} onChange={setChosen}>
              {fresh.map((u) => (
                <Checkbox key={keyOf(u)} value={keyOf(u)}>
                  {USE_LABEL[u.kind]}: {u.name}
                </Checkbox>
              ))}
            </Checkbox.Group>
            <Checkbox className="!mb-3" checked={restart} onChange={(e) => setRestart(e.target.checked)}>
              Restart running services so they use the new password at once
            </Checkbox>
          </>
        )}
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            Cancel
          </Button>
          {fresh.length > 0 ? (
            <Button variant="primary" size="small" disabled={!chosen.length} loading={add.isPending} onClick={() => void save()}>
              Add {chosen.length || ''}
            </Button>
          ) : (
            <Button variant="primary" size="small" disabled={!targetId || !viaId} loading={find.isPending} onClick={() => void look()}>
              Look for them
            </Button>
          )}
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default AddDependenciesModal;
