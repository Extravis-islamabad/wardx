import { KeyOutlined } from '@ant-design/icons';
import { Alert, Divider, Input } from 'antd';
import { useState, type FormEvent } from 'react';
import { Button, FormField, Text } from '@/components';
import { useAuth } from '@/context/AuthContext';
import { MFA_CODE_LENGTH, MFA_CODE_MAX_LENGTH } from '@/features/auth/constants';
import { KEYS_NEED, keysWorkHere } from '@/features/auth/securityKeys';
import { errorMessage } from '@/utils/notifyApiError';

/** Second sign-in step: a security key, or a code from the app or the recovery list. */
export function MfaCodeStep() {
  const { verifyCode, verifyKey, codeMethods, cancelCode } = useAuth();
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState<'code' | 'key' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const app = codeMethods.includes('app');
  const key = codeMethods.includes('key');
  const canUseKey = key && keysWorkHere();

  const run = async (how: 'code' | 'key') => {
    setBusy(how);
    setError(null);
    try {
      await (how === 'key' ? verifyKey() : verifyCode(code));
    } catch (err) {
      setError(errorMessage(err));
      setCode('');
    } finally {
      setBusy(null);
    }
  };

  return (
    <>
      {error && <Alert className="!mb-2" type="error" showIcon title={error} />}
      {key && !canUseKey && <Alert className="!mb-2" type="info" showIcon title={KEYS_NEED} />}
      {canUseKey && (
        <>
          <Button
            variant="primary"
            block
            autoFocus
            icon={<KeyOutlined />}
            loading={busy === 'key'}
            disabled={busy === 'code'}
            onClick={() => void run('key')}
          >
            Use your security key
          </Button>
          <Divider plain>or</Divider>
        </>
      )}
      <Text variant="caption" className="mb-4 text-center">
        {app
          ? 'Enter the 6-digit code from your authenticator app, or a recovery code.'
          : 'Enter one of your recovery codes.'}
      </Text>
      <form
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          void run('code');
        }}
      >
        <FormField label={app ? 'Authentication code' : 'Recovery code'} htmlFor="mfa-code" className="mb-6">
          <Input
            id="mfa-code"
            prefix={<KeyOutlined />}
            autoFocus={!canUseKey}
            autoComplete="one-time-code"
            inputMode={app ? 'numeric' : 'text'}
            maxLength={MFA_CODE_MAX_LENGTH}
            value={code}
            onChange={(e) => setCode(e.target.value)}
          />
        </FormField>
        <Button
          variant={canUseKey ? 'admin' : 'primary'}
          type="submit"
          block
          loading={busy === 'code'}
          disabled={code.trim().length < MFA_CODE_LENGTH || busy === 'key'}
        >
          Verify
        </Button>
        <Button variant="ghost" block className="!mt-2" onClick={cancelCode}>
          Use a different account
        </Button>
      </form>
    </>
  );
}

export default MfaCodeStep;
