import { PlusOutlined } from '@ant-design/icons';
import { Input, Modal, Typography } from 'antd';
import { useState } from 'react';
import { Box, Button, FormField, ModalFooter, ModalTitle } from '@/components';
import { useAuth } from '@/context/AuthContext';
import { useAddSecurityKey, useRemoveSecurityKey, useSecurityKeys } from '@/features/auth/hooks';
import { KEYS_NEED, keysWorkHere } from '@/features/auth/securityKeys';
import type { MfaProof, SecurityKey } from '@/services/auth-services';
import { fromNow } from '@/utils/format';
import { notify } from '@/utils/notify';
import { notifyKeyError } from '@/features/auth/notifyKeyError';
import { CodePromptModal } from './CodePromptModal';

interface SecurityKeysProps {
  /** Two-step sign-in is on already, so a change has to be confirmed with it. */
  enabled: boolean;
  onCodes: (codes: string[]) => void;
}

/** The signed-in person's security keys and passkeys. */
export function SecurityKeys({ enabled, onCodes }: SecurityKeysProps) {
  const { adoptTokens } = useAuth();
  const keys = useSecurityKeys();
  const { mutateAsync: add, isPending: adding } = useAddSecurityKey();
  const { mutateAsync: remove } = useRemoveSecurityKey();
  const [name, setName] = useState<string | null>(null);
  const [proving, setProving] = useState(false);
  const [removing, setRemoving] = useState<SecurityKey | null>(null);

  const finish = async (proof?: MfaProof) => {
    const result = await add({ name: name?.trim() || 'Security key', proof });
    if (result.tokens) adoptTokens(result.tokens.access_token, result.tokens.refresh_token);
    if (result.recovery_codes.length) onCodes(result.recovery_codes);
    notify.success('Security key added');
    setProving(false);
    setName(null);
  };

  if (!keysWorkHere() && !keys.data?.length) return <Typography.Text type="secondary">{KEYS_NEED}</Typography.Text>;

  return (
    <>
      {keys.data?.map((k) => (
        <div
          key={k.id}
          className="mb-2 flex items-center justify-between gap-2 rounded border border-(--border) px-3 py-2"
        >
          <div>
            {k.name}
            <div className="text-xs opacity-65">
              For {k.host} · {k.last_used_at ? `used ${fromNow(k.last_used_at)}` : 'not used yet'}
            </div>
          </div>
          <Button variant="admin" size="small" onClick={() => setRemoving(k)}>
            Remove
          </Button>
        </div>
      ))}
      <Button variant="admin" icon={<PlusOutlined />} disabled={!keysWorkHere()} onClick={() => setName('')}>
        Add a security key
      </Button>

      <Modal
        open={name !== null && !proving}
        title={<ModalTitle>Add a security key</ModalTitle>}
        onCancel={() => setName(null)}
        footer={null}
        destroyOnHidden
      >
        <Box className="border-0 px-2">
          <FormField
            label="Name"
            htmlFor="key-name"
            hint="A USB or NFC key, or a passkey on this computer (Windows Hello, Touch ID) or your phone."
          >
            <Input
              id="key-name"
              autoFocus
              maxLength={80}
              placeholder="Blue YubiKey"
              value={name ?? ''}
              onChange={(e) => setName(e.target.value)}
            />
          </FormField>
          <ModalFooter>
            <Button variant="admin" size="small" onClick={() => setName(null)}>
              Cancel
            </Button>
            <Button
              variant="primary"
              size="small"
              loading={adding}
              onClick={() => (enabled ? setProving(true) : void finish().catch(notifyKeyError))}
            >
              Continue
            </Button>
          </ModalFooter>
        </Box>
      </Modal>
      <CodePromptModal
        open={proving}
        title="First confirm that it is you"
        confirmLabel="Continue"
        onClose={() => setProving(false)}
        onSubmit={finish}
      />
      <CodePromptModal
        open={removing !== null}
        title={`Remove ${removing?.name ?? ''}`}
        confirmLabel="Remove key"
        danger
        onClose={() => setRemoving(null)}
        onSubmit={async (proof) => {
          if (!removing) return;
          await remove({ id: removing.id, proof });
          notify.success('Security key removed');
          setRemoving(null);
        }}
      />
    </>
  );
}

export default SecurityKeys;
