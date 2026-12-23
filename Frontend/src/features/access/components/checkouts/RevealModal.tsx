import { Alert, Descriptions, Modal } from 'antd';
import { useEffect, useState } from 'react';
import { Box, Button, ModalFooter, ModalTitle } from '@/components';
import { SecretValues } from '@/features/access/components/SecretValue';
import { REVEAL_AUTO_HIDE_SECONDS } from '@/features/access/constants';
import { useRevealCheckout } from '@/features/access/hooks';
import type { Checkout, RevealedSecret } from '@/services/access-services';
import { fmtTime } from '@/utils/format';
import { errorMessage } from '@/utils/notifyApiError';

/** Fetches the secret only when opened (each reveal is audited) and drops it on close or after the timer. */
export function RevealModal({ checkout, onClose }: { checkout: Checkout | null; onClose: () => void }) {
  const { mutateAsync: reveal } = useRevealCheckout();
  const [secret, setSecret] = useState<RevealedSecret | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [left, setLeft] = useState(REVEAL_AUTO_HIDE_SECONDS);

  useEffect(() => {
    setSecret(null);
    setError(null);
    setLeft(REVEAL_AUTO_HIDE_SECONDS);
    if (!checkout) return;
    let cancelled = false;
    reveal(checkout.id)
      .then((s) => !cancelled && setSecret(s))
      .catch((e: unknown) => !cancelled && setError(errorMessage(e)));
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

  return (
    <Modal open={!!checkout} title={<ModalTitle>Credential</ModalTitle>} onCancel={onClose} footer={null} destroyOnHidden>
      <Box className="px-2 border-0">
        {error && <Alert type="error" showIcon title={error} />}
        {checkout && (
          <Descriptions column={1} size="small" className="!mb-2">
            <Descriptions.Item label="Target">
              {checkout.account?.target_name} ({checkout.account?.target_address})
            </Descriptions.Item>
            <Descriptions.Item label="Username">{checkout.account?.username}</Descriptions.Item>
            <Descriptions.Item label="Check-out ends">{fmtTime(checkout.expires_at)}</Descriptions.Item>
          </Descriptions>
        )}
        {secret && (
          <>
            <SecretValues secret={secret} />
            <Alert
              className="!mt-3"
              type="info"
              showIcon
              title={`This reveal was recorded in the audit trail. Hides in ${left}s.`}
            />
          </>
        )}
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            Close
          </Button>
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default RevealModal;
