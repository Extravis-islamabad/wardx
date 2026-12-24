import { KeyOutlined, MobileOutlined } from '@ant-design/icons';
import { Alert, Divider, Input } from 'antd';
import { useState, type FormEvent } from 'react';
import { Button, FormField, Text } from '@/components';
import { useAuth, type SecondStepAsk } from '@/context/AuthContext';
import { MFA_ANSWER_MAX_LENGTH, MFA_CODE_LENGTH } from '@/features/auth/constants';
import { KEYS_NEED, keysWorkHere } from '@/features/auth/securityKeys';
import { errorMessage } from '@/utils/notifyApiError';

type How = 'code' | 'key' | 'push';

const explain = ({ methods, provider, prompt }: SecondStepAsk): string => {
  if (prompt) return prompt;
  const codes = [
    methods.includes('app') && 'the 6-digit code from your authenticator app',
    methods.includes('passcode') && `a code of ${provider}`,
    (methods.includes('app') || methods.includes('key')) && 'a recovery code',
  ].filter(Boolean);
  return `Enter ${codes.join(', or ')}.`;
};

/** Second sign-in step: a security key, a request to the phone, or a code. */
export function MfaCodeStep({ ask }: { ask: SecondStepAsk }) {
  const { verifyCode, verifyKey, verifyPush, cancelCode } = useAuth();
  const [code, setCode] = useState('');
  const [busy, setBusy] = useState<How | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { methods, provider, prompt } = ask;
  const key = methods.includes('key');
  const canUseKey = key && keysWorkHere();
  const push = methods.includes('push');
  // Whatever a company's system takes; ours are never shorter than six.
  const shortest = provider || prompt ? 1 : MFA_CODE_LENGTH;
  const onlyRecovery = key && methods.length === 1;

  const run = async (how: How) => {
    setBusy(how);
    setError(null);
    try {
      await { key: verifyKey, push: verifyPush, code: () => verifyCode(code.trim()) }[how]();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setCode('');
      setBusy(null);
    }
  };

  return (
    <>
      {error && <Alert className="!mb-2" type="error" showIcon title={error} />}
      {key && !canUseKey && <Alert className="!mb-2" type="info" showIcon title={KEYS_NEED} />}
      {canUseKey && (
        <Button
          variant="primary"
          block
          autoFocus
          icon={<KeyOutlined />}
          loading={busy === 'key'}
          disabled={!!busy && busy !== 'key'}
          onClick={() => void run('key')}
        >
          Use your security key
        </Button>
      )}
      {push && (
        <Button
          variant={canUseKey ? 'admin' : 'primary'}
          block
          className={canUseKey ? '!mt-2' : undefined}
          icon={<MobileOutlined />}
          loading={busy === 'push'}
          disabled={!!busy && busy !== 'push'}
          onClick={() => void run('push')}
        >
          {busy === 'push' ? 'Answer the request on your phone' : `Ask my phone with ${provider}`}
        </Button>
      )}
      {(canUseKey || push) && <Divider plain>or</Divider>}
      <Text variant="caption" className="mb-4 text-center">
        {explain(ask)}
      </Text>
      <form
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          void run('code');
        }}
      >
        <FormField
          label={prompt ? 'Your answer' : onlyRecovery ? 'Recovery code' : 'Authentication code'}
          htmlFor="mfa-code"
          className="mb-6"
        >
          <Input
            id="mfa-code"
            prefix={<KeyOutlined />}
            autoFocus={!canUseKey && !push}
            autoComplete="one-time-code"
            inputMode={methods.includes('app') && !provider ? 'numeric' : 'text'}
            maxLength={MFA_ANSWER_MAX_LENGTH}
            value={code}
            onChange={(e) => setCode(e.target.value)}
          />
        </FormField>
        <Button
          variant={canUseKey || push ? 'admin' : 'primary'}
          type="submit"
          block
          loading={busy === 'code'}
          disabled={code.trim().length < shortest || (!!busy && busy !== 'code')}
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
