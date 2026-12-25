import { Alert, Descriptions, Modal } from 'antd';
import { useEffect, useState } from 'react';
import { Box, Button, FormField, ModalFooter, ModalTitle } from '@/components';
import { SecretValues } from '@/features/access/components/SecretValue';
import { LockPasswordInput } from '@/features/extra-locks/components/LockPasswordInput';
import { REVEAL_AUTO_HIDE_SECONDS } from '@/features/access/constants';
import { useRevealCheckout } from '@/features/access/hooks';
import type { Checkout, RevealedSecret } from '@/services/access-services';
import { fmtTime } from '@/utils/format';
import { apiErrorCode, errorMessage } from '@/utils/notifyApiError';

/** Fetches the secret only when opened (each reveal is audited) and drops it on close or after the timer. */
export function RevealModal({ checkout, onClose }: { checkout: Checkout | null; onClose: () => void }) {
  const { mutateAsync: reveal, isPending } = useRevealCheckout();
  const [secret, setSecret] = useState<RevealedSecret | null>(null);
  const [error, setError] = useState<string | null>(null);
  // The credential has an extra lock, and this is what was typed for it.
  const [locked, setLocked] = useState(false);
  const [lockPassword, setLockPassword] = useState('');
  const [left, setLeft] = useState(REVEAL_AUTO_HIDE_SECONDS);

  useEffect(() => {
    setSecret(null);
    setError(null);
    setLocked(false);
    setLockPassword('');
    setLeft(REVEAL_AUTO_HIDE_SECONDS);
    if (!checkout) return;
    let cancelled = false;
    reveal({ id: checkout.id })
      .then((s) => !cancelled && setSecret(s))
      .catch((e: unknown) => {
        if (cancelled) return;
        if (apiErrorCode(e) === 'extra_lock_password') setLocked(true);
        else setError(errorMessage(e));
      });
    return () => {
      cancelled = true;
    };
  }, [checkout, reveal]);

  useEffect(() => {
    if (!secret) return;
    const t = setInterval(() => setLeft((s) => s - 1), 1000);
    return () => clearInterval(t);
  }, [secret]);

  useEffect(() => {
    if (left <= 0) onClose();
  }, [left, onClose]);

  const unlock = async () => {
    if (!checkout || !lockPassword) return;
    setError(null);
    try {
      setSecret(await reveal({ id: checkout.id, lockPassword }));
      setLocked(false);
    } catch (e) {
      setError(errorMessage(e));
    }
    setLockPassword('');
  };

  return (
    <Modal open={!!checkout} title={<ModalTitle>Credential</ModalTitle>} onCancel={onClose} footer={null} destroyOnHidden>
      <Box className="px-2 border-0">
        {error && <Alert type="error" showIcon title={error} />}
        {checkout && (
          <Descriptions column={1} size="small" className="!mb-2">
            <Descriptions.Item label="Asset">
              {checkout.account?.target_name} ({checkout.account?.target_address})
            </Descriptions.Item>
            <Descriptions.Item label="Username">{checkout.account?.username}</Descriptions.Item>
            <Descriptions.Item label="Access ends">{fmtTime(checkout.expires_at)}</Descriptions.Item>
          </Descriptions>
        )}
        {locked && (
          <FormField
            label="Your lock password"
            htmlFor="reveal-lock-password"
            hint="This credential has an extra lock"
          >
            <LockPasswordInput
              id="reveal-lock-password"
              autoFocus
              value={lockPassword}
              onChange={(e) => setLockPassword(e.target.value)}
              onPressEnter={() => void unlock()}
            />
          </FormField>
        )}
        {secret && (
          <>
            <SecretValues secret={secret} />
            <Alert
              className="!mt-3"
              type="info"
              showIcon
              title={`This reveal was recorded in the activity log. Hides in ${left}s.`}
            />
          </>
        )}
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            Close
          </Button>
          {locked && (
            <Button
              variant="primary"
              size="small"
              disabled={!lockPassword}
              loading={isPending}
              onClick={() => void unlock()}
            >
              Open
            </Button>
          )}
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default RevealModal;
