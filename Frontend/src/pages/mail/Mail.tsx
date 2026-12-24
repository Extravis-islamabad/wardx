import { Alert, Typography } from 'antd';
import { useState } from 'react';
import { Button, ConfirmModal, PageShell, SectionCard } from '@/components';
import { MailServerForm } from '@/features/mail/components';
import { useMailServer, useRemoveMailServer, useTestMailServer } from '@/features/mail/hooks';
import { fromNow } from '@/utils/format';
import { notify } from '@/utils/notify';

/** The company's mail server: what rings the bell in PAMX is also mailed. */
export default function Mail() {
  const { data, isLoading } = useMailServer();
  const { mutateAsync: test, isPending: testing } = useTestMailServer();
  const { mutateAsync: remove } = useRemoveMailServer();
  const [removing, setRemoving] = useState(false);

  const onTest = async () => {
    try {
      notify.success((await test()).message ?? 'Sent');
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  return (
    <PageShell
      title="E-mail"
      description="Requests to decide, answers, reports and automation rules also go out by e-mail, to everyone with an address under Users. Each person chooses what they want under Security."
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
          title={`The last message did not go out (${fromNow(data.last_problem_at)})`}
          description={`${data.last_problem}. When the server is away, PAMX keeps trying for a day.`}
        />
      )}
      <SectionCard title="Your mail server" loading={isLoading} className="max-w-3xl">
        <MailServerForm current={data ?? null} />
      </SectionCard>
      {data && (
        <SectionCard title="Try it" className="max-w-3xl">
          <Typography.Paragraph>
            Save first. PAMX then mails you.{data.last_sent_at && ` The last message went out ${fromNow(data.last_sent_at)}.`}
          </Typography.Paragraph>
          <Button variant="admin" loading={testing} onClick={() => void onTest()}>
            Mail me
          </Button>
        </SectionCard>
      )}
      <ConfirmModal
        open={removing}
        danger
        title="Remove the mail server?"
        description="Notifications then stay in PAMX only. Messages still waiting are not sent."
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
