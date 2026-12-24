import { Switch, Typography } from 'antd';
import { SectionCard } from '@/components';
import { useMailPreferences, useSetMailPreferences } from '@/features/mail/hooks';
import type { MailTopic } from '@/services/mail-services';

const TOPICS: { topic: MailTopic; label: string }[] = [
  { topic: 'to_decide', label: 'Requests waiting for my decision' },
  { topic: 'my_requests', label: 'What became of my own requests' },
  { topic: 'reports', label: 'Reports that are ready' },
  { topic: 'events', label: 'Event rules, and problems with what I set up' },
];

/** What the signed-in person gets by e-mail. Hidden while they are not mailed at all. */
export function MailPreferences() {
  const { data } = useMailPreferences();
  const { mutate, isPending } = useSetMailPreferences();
  if (!data?.address) return null;
  const { address, ...wishes } = data;
  return (
    <SectionCard title="E-mail" className="max-w-3xl">
      <Typography.Paragraph>
        PAMX mails you at <b>{address}</b>. What you have read here by then is not mailed.
      </Typography.Paragraph>
      <div className="flex flex-col gap-3">
        {TOPICS.map(({ topic, label }) => (
          <label key={topic} className="flex items-center gap-3">
            <Switch
              size="small"
              disabled={isPending}
              checked={wishes[topic]}
              onChange={(on) => mutate({ ...wishes, [topic]: on })}
            />
            {label}
          </label>
        ))}
      </div>
    </SectionCard>
  );
}

export default MailPreferences;
