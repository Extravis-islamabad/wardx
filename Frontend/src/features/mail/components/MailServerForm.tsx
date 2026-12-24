import { zodResolver } from '@hookform/resolvers/zod';
import { Input, InputNumber, Segmented, Switch } from 'antd';
import { useEffect } from 'react';
import { Controller, useForm } from 'react-hook-form';
import { Button, FormField } from '@/components';
import { useSaveMailServer } from '@/features/mail/hooks';
import {
  MAIL_PORT,
  MAIL_SECURITY,
  mailServerPayload,
  mailServerSchema,
  mailServerValues,
  type MailServerValues,
} from '@/features/mail/schemas/mailServerSchema';
import type { MailServer } from '@/services/mail-services';
import { notify } from '@/utils/notify';

type TextName = 'host' | 'ca_pem' | 'username' | 'password' | 'from_address' | 'from_name' | 'console_url';

/** The company's mail server, and who messages come from. */
export function MailServerForm({ current }: { current: MailServer | null }) {
  const { mutateAsync: save, isPending } = useSaveMailServer();
  const {
    control,
    handleSubmit,
    reset,
    watch,
    getValues,
    setValue,
    formState: { errors },
  } = useForm<MailServerValues>({ resolver: zodResolver(mailServerSchema), defaultValues: mailServerValues(current) });
  const encrypted = watch('security') !== 'none';

  useEffect(() => reset(mailServerValues(current)), [current, reset]);

  const onSubmit = async (values: MailServerValues) => {
    try {
      await save(mailServerPayload(values));
      notify.success('Saved');
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  const text = (name: TextName, label: string, hint?: string, placeholder?: string) => (
    <FormField label={label} htmlFor={`mail-${name}`} hint={hint} error={errors[name]?.message}>
      <Controller
        control={control}
        name={name}
        render={({ field }) => {
          const props = { ...field, id: `mail-${name}`, placeholder, status: errors[name] ? ('error' as const) : undefined };
          if (name === 'ca_pem') return <Input.TextArea {...props} rows={3} className="font-mono" />;
          if (name === 'password') return <Input.Password {...props} autoComplete="new-password" />;
          return <Input {...props} autoComplete="off" />;
        }}
      />
    </FormField>
  );
  const toggle = (name: 'brief' | 'enabled', label: string, hint: string) => (
    <FormField label={label} htmlFor={`mail-${name}`} hint={hint}>
      <Controller
        control={control}
        name={name}
        render={({ field }) => <Switch id={`mail-${name}`} checked={field.value} onChange={field.onChange} />}
      />
    </FormField>
  );

  return (
    <form onSubmit={handleSubmit(onSubmit)}>
      <FormField
        label="Encryption"
        htmlFor="mail-security"
        hint={encrypted ? "The server's certificate is checked." : 'Anyone on the way can read the messages. No login is possible.'}
      >
        <Controller
          control={control}
          name="security"
          render={({ field }) => (
            <Segmented
              id="mail-security"
              value={field.value}
              options={MAIL_SECURITY}
              onChange={(v) => {
                const next = v as MailServerValues['security'];
                if (getValues('port') === MAIL_PORT[field.value]) setValue('port', MAIL_PORT[next]);
                field.onChange(next);
              }}
            />
          )}
        />
      </FormField>
      <div className="grid grid-cols-1 gap-x-3 sm:grid-cols-[1fr_8rem]">
        {text('host', 'Mail server', undefined, 'smtp.example.com')}
        <FormField label="Port" htmlFor="mail-port" error={errors.port?.message}>
          <Controller
            control={control}
            name="port"
            render={({ field }) => <InputNumber {...field} id="mail-port" className="!w-full" min={1} max={65535} />}
          />
        </FormField>
      </div>
      {encrypted && (
        <>
          <div className="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
            {text('username', 'Login', 'Empty if the server asks for none.')}
            {text(
              'password',
              'Password',
              current?.username ? 'Leave empty to keep it. Another server needs it again.' : 'Stored encrypted and never shown.',
            )}
          </div>
          {text(
            'ca_pem',
            'Certificate authority (optional)',
            'For a server with a certificate of your own authority.',
            '-----BEGIN CERTIFICATE-----',
          )}
        </>
      )}
      <div className="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
        {text('from_address', 'Sent from', undefined, 'pamx@example.com')}
        {text('from_name', "Sender's name")}
      </div>
      {text('console_url', "PAMX's address", 'Where the button in each message leads.')}
      {toggle('brief', 'Without details', 'Messages say only that there is something new in PAMX, not what.')}
      {toggle('enabled', 'Active', 'Off: notifications stay in PAMX only.')}
      <Button variant="primary" htmlType="submit" loading={isPending}>
        Save
      </Button>
    </form>
  );
}

export default MailServerForm;
