import { Alert, Input, Typography } from 'antd';
import { useState } from 'react';
import { Button, ConfirmModal, PageShell, SectionCard } from '@/components';
import { SecondStepForm } from '@/features/identity/components';
import { useRemoveSecondStep, useSecondStep, useTestSecondStep } from '@/features/identity/hooks';
import { fromNow } from '@/utils/format';
import { notify } from '@/utils/notify';

/** The company's own system for the second step of signing in: RADIUS or Duo. */
export default function SecondStep() {
  const { data, isLoading } = useSecondStep();
  const { mutateAsync: test, isPending: testing } = useTestSecondStep();
  const { mutateAsync: remove } = useRemoveSecondStep();
  const [code, setCode] = useState('');
  const [removing, setRemoving] = useState(false);
  const canPush = data?.kind === 'duo' || !!data?.push_word;

  const onTest = async () => {
    try {
      notify.success(await test(code.trim()));
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
    setCode('');
  };

  return (
    <PageShell
      title="Two-step sign-in"
      description="After the password, PAMX can ask your company's RADIUS server or Duo. Authenticator apps and security keys that people set up themselves keep working beside it."
      actions={
        data && (
          <Button variant="danger" onClick={() => setRemoving(true)}>
            Remove
          </Button>
        )
      }
    >
      {data?.last_problem && (
        <Alert
          type="warning"
          showIcon
          title={`It could not be asked ${fromNow(data.last_problem_at)}`}
          description={data.last_problem}
        />
      )}
      <SectionCard title="Your system" loading={isLoading} className="max-w-3xl">
        <SecondStepForm current={data ?? null} />
      </SectionCard>
      {data && (
        <SectionCard title="Try it on yourself" className="max-w-3xl">
          <Typography.Paragraph>
            Save first. PAMX asks it about your own user name{canPush ? '; leave the code empty to be asked on your phone' : ''}.
          </Typography.Paragraph>
          <div className="flex gap-2">
            <Input
              aria-label="Code"
              className="max-w-60"
              placeholder="Your code"
              value={code}
              onChange={(e) => setCode(e.target.value)}
            />
            <Button variant="admin" loading={testing} disabled={!canPush && !code.trim()} onClick={() => void onTest()}>
              Try
            </Button>
          </div>
        </SectionCard>
      )}
      <ConfirmModal
        open={removing}
        danger
        title={`Remove ${data?.name ?? ''}?`}
        description="People without an app or security key of their own then sign in with only their password, unless their role requires a second step: those set one up at their next sign-in."
        confirmLabel="Remove"
        onCancel={() => setRemoving(false)}
        onConfirm={async () => {
          try {
            await remove();
            notify.success('Removed');
            setRemoving(false);
          } catch {
            // apiClient's interceptor already toasted the failure.
          }
        }}
      />
    </PageShell>
  );
}
