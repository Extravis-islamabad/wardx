import { KeyOutlined } from '@ant-design/icons';
import { Divider, Input, Modal } from 'antd';
import { useEffect, useState } from 'react';
import { Box, Button, FormField, ModalFooter, ModalTitle } from '@/components';
import { MFA_CODE_LENGTH } from '@/features/auth/constants';
import { useMfaStatus, useSecurityKeys } from '@/features/auth/hooks';
import { notifyKeyError } from '@/features/auth/notifyKeyError';
import { keysWorkHere, signWithKey } from '@/features/auth/securityKeys';
import { mfaService, type MfaProof } from '@/services/auth-services';

interface CodePromptModalProps {
  open: boolean;
  title: string;
  confirmLabel: string;
  danger?: boolean;
  /** Rejects to keep the modal open; the failure was already toasted. */
  onSubmit: (proof: MfaProof) => Promise<unknown>;
  onClose: () => void;
}

/** Asks for a current code or a security key before a change to the second step. */
export function CodePromptModal({ open, title, confirmLabel, danger, onSubmit, onClose }: CodePromptModalProps) {
  const app = !!useMfaStatus().data?.app;
  const hasKeys = !!useSecurityKeys().data?.length && keysWorkHere();
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState<'code' | 'key' | null>(null);

  useEffect(() => {
    if (open) setCode('');
  }, [open]);

  const submit = async (how: 'code' | 'key') => {
    setBusy(how);
    try {
      await onSubmit(how === 'code' ? { code } : { key: await signWithKey((await mfaService.confirm()).data) });
    } catch (e) {
      notifyKeyError(e);
    } finally {
      setBusy(null);
    }
  };

  return (
    <Modal open={open} title={<ModalTitle>{title}</ModalTitle>} onCancel={onClose} footer={null} destroyOnHidden>
      <Box className="px-2 border-0">
        {hasKeys && (
          <>
            <Button
              variant="primary"
              block
              icon={<KeyOutlined />}
              loading={busy === 'key'}
              disabled={busy === 'code'}
              onClick={() => void submit('key')}
            >
              Use a security key
            </Button>
            <Divider plain>or</Divider>
          </>
        )}
        <FormField label={app ? 'Authentication code' : 'Recovery code'} htmlFor="mfa-prompt-code">
          <Input
            id="mfa-prompt-code"
            autoFocus={!hasKeys}
            placeholder={app ? 'Code from your app' : 'One of your saved codes'}
            value={code}
            onChange={(e) => setCode(e.target.value)}
          />
        </FormField>
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            Cancel
          </Button>
          <Button
            variant={danger ? 'danger' : 'primary'}
            size="small"
            disabled={code.trim().length < MFA_CODE_LENGTH || busy === 'key'}
            loading={busy === 'code'}
            onClick={() => void submit('code')}
          >
            {confirmLabel}
          </Button>
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default CodePromptModal;
