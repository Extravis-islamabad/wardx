import { Alert, Space, Typography } from 'antd';
import { useState } from 'react';
import { Button, PageShell, SectionCard, StatusTag } from '@/components';
import { StatusVariant } from '@/constants/enums/status';
import { useAuth } from '@/context/AuthContext';
import { CodePromptModal, ConnectedApps, MfaEnrol, RecoveryCodesModal, SecurityKeys } from '@/features/auth/components';
import { MfaPromptMode } from '@/features/auth/constants';
import { useDisableMfa, useMfaStatus, useRegenerateRecoveryCodes } from '@/features/auth/hooks';
import { MailPreferences } from '@/features/mail/components';
import { LockPasswordCard } from '@/features/extra-locks/components';
import { OnYourPhone } from '@/features/notify/components';
import { notify } from '@/utils/notify';
import SecurityKpis from '@/features/auth/components/security/SecurityKpis';

export default function Security() {
  const { user, needsMfaEnrolment } = useAuth();
  const [codes, setCodes] = useState<string[] | null>(null);
  const [prompt, setPrompt] = useState<MfaPromptMode | null>(null);
  const status = useMfaStatus();
  const { mutateAsync: disableMfa } = useDisableMfa();
  const { mutateAsync: regenerateCodes } = useRegenerateRecoveryCodes();
  const enabled = !!status.data?.enabled;
  const app = !!status.data?.app;
  const provider = status.data?.provider;

  return (
    <PageShell kpis={<SecurityKpis />} title="Security">
      {needsMfaEnrolment && (
        <Alert
          type="warning"
          showIcon
          title={`Your role (${user?.custom_role_name ?? user?.role}) requires multi-factor authentication. Set it up to continue using PAMX.`}
        />
      )}
      <SectionCard
        loading={status.isLoading}
        title={
          <Space>
            Two-step sign-in
            <StatusTag label={enabled ? 'on' : 'off'} variant={enabled ? StatusVariant.SUCCESS : StatusVariant.WARNING} />
          </Space>
        }
        className="max-w-3xl"
      >
        {enabled ? (
          <>
            <Typography.Paragraph>
              Signing in asks for {app ? 'a code from your authenticator app' : 'your security key'}. You have{' '}
              <b>{status.data?.recovery_codes_left ?? 0}</b> unused recovery codes.{' '}
              {app
                ? 'The SSH gateway asks for the code too.'
                : 'The SSH gateway cannot ask for a key: get a one-time password from a credential’s Connect button.'}
            </Typography.Paragraph>
            <Space wrap>
              <Button variant="admin" onClick={() => setPrompt(MfaPromptMode.REGENERATE)}>
                New recovery codes
              </Button>
              {!status.data?.required && (
                <Button variant="danger" onClick={() => setPrompt(MfaPromptMode.DISABLE)}>
                  Turn off
                </Button>
              )}
            </Space>
          </>
        ) : (
          <>
            <Typography.Paragraph>
              Add a second step to sign-in, after your password: a code from an authenticator app on your phone, or a
              security key. A key cannot be tricked by a page that only looks like PAMX.
              {provider && ` Until then ${provider} is asked when you sign in; one of your own also works when it is down.`}
            </Typography.Paragraph>
          </>
        )}
        {!app && !status.isLoading && (
          <div className={enabled ? 'mt-4' : undefined}>
            <MfaEnrol enabled={enabled} onEnabled={setCodes} />
          </div>
        )}
        <Typography.Title level={5} className="!mt-6">
          Security keys
        </Typography.Title>
        <SecurityKeys enabled={enabled} onCodes={setCodes} />
      </SectionCard>
      <ConnectedApps />
      <OnYourPhone />
      <LockPasswordCard />
      <MailPreferences />
      <RecoveryCodesModal codes={codes} onDone={() => setCodes(null)} />
      <CodePromptModal
        open={prompt === MfaPromptMode.DISABLE}
        title="Turn off two-step sign-in"
        confirmLabel="Turn off"
        danger
        onClose={() => setPrompt(null)}
        onSubmit={async (c) => {
          await disableMfa(c);
          notify.success('Two-step sign-in is off');
          setPrompt(null);
        }}
      />
      <CodePromptModal
        open={prompt === MfaPromptMode.REGENERATE}
        title="Replace recovery codes"
        confirmLabel="Generate"
        onClose={() => setPrompt(null)}
        onSubmit={async (c) => {
          const r = await regenerateCodes(c);
          setPrompt(null);
          setCodes(r?.recovery_codes ?? []);
        }}
      />
    </PageShell>
  );
}
