import { zodResolver } from '@hookform/resolvers/zod';
import { Input, InputNumber, Segmented, Select, Switch } from 'antd';
import { useEffect, type ReactNode } from 'react';
import { Controller, useForm } from 'react-hook-form';
import { Button, FormField } from '@/components';
import { useRoles, useSaveSecondStep } from '@/features/identity/hooks';
import {
  SECOND_STEP_KINDS,
  secondStepPayload,
  secondStepSchema,
  secondStepValues,
  type SecondStepValues,
} from '@/features/identity/schemas/secondStepSchema';
import type { SecondStep } from '@/services/identity-services';
import { notify } from '@/utils/notify';

type TextName = 'name' | 'servers' | 'push_word' | 'api_host' | 'client_id' | 'secret';

/** How PAMX reaches the company's RADIUS server or Duo, and for whom. */
export function SecondStepForm({ current }: { current: SecondStep | null }) {
  const roles = useRoles();
  const { mutateAsync: save, isPending } = useSaveSecondStep();
  const {
    control,
    handleSubmit,
    reset,
    watch,
    formState: { errors },
  } = useForm<SecondStepValues>({ resolver: zodResolver(secondStepSchema), defaultValues: secondStepValues(current) });
  const radius = watch('kind') === 'radius';

  useEffect(() => reset(secondStepValues(current)), [current, reset]);

  const onSubmit = async (values: SecondStepValues) => {
    try {
      await save(secondStepPayload(values));
      notify.success('Saved');
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  const text = (name: TextName, label: string, hint?: ReactNode, placeholder?: string) => (
    <FormField label={label} htmlFor={`step-${name}`} hint={hint} error={errors[name]?.message}>
      <Controller
        control={control}
        name={name}
        render={({ field }) => {
          const props = { ...field, id: `step-${name}`, placeholder, status: errors[name] ? ('error' as const) : undefined };
          if (name === 'servers') return <Input.TextArea {...props} rows={2} className="font-mono" />;
          if (name === 'secret') return <Input.Password {...props} autoComplete="new-password" />;
          return <Input {...props} autoComplete="off" />;
        }}
      />
    </FormField>
  );
  const secretHint = current
    ? 'Leave empty to keep it. A new address needs it again.'
    : 'Stored encrypted and never shown.';

  return (
    <form onSubmit={handleSubmit(onSubmit)}>
      <FormField label="System" htmlFor="step-kind">
        <Controller
          control={control}
          name="kind"
          render={({ field }) => (
            <Segmented id="step-kind" value={field.value} onChange={field.onChange} options={SECOND_STEP_KINDS} />
          )}
        />
      </FormField>
      {text('name', 'Name', 'What people call it; they see it when they sign in.', radius ? 'Token server' : 'Duo')}
      {radius ? (
        <>
          {text(
            'servers',
            'Servers',
            'One a line, asked in this order. The port is 1812 unless given. Add PAMX there as a client (NAS).',
            'radius1.example.com',
          )}
          {text('secret', 'Shared secret', secretHint)}
          {text(
            'push_word',
            'Word that asks the phone (optional)',
            'Some servers send a request to the phone when they get this instead of a code, often "push". Empty: people always type a code.',
          )}
          <FormField
            label="Wait for an answer (seconds)"
            htmlFor="step-timeout"
            hint="Long enough to answer the phone."
            error={errors.timeout_seconds?.message}
          >
            <Controller
              control={control}
              name="timeout_seconds"
              render={({ field }) => <InputNumber {...field} id="step-timeout" min={3} max={60} />}
            />
          </FormField>
        </>
      ) : (
        <>
          {text('api_host', 'API hostname', 'From the application "Auth API" in the Duo Admin Panel.', 'api-1a2b3c4d.duosecurity.com')}
          {text('client_id', 'Integration key')}
          {text('secret', 'Secret key', secretHint)}
        </>
      )}
      <FormField label="It knows people by" htmlFor="step-send-name">
        <Controller
          control={control}
          name="send_name"
          render={({ field }) => (
            <Segmented
              id="step-send-name"
              {...field}
              options={[
                { value: 'username', label: 'User name' },
                { value: 'email', label: 'E-mail address' },
              ]}
            />
          )}
        />
      </FormField>
      <FormField label="Who it asks" htmlFor="step-roles" hint="Empty: everyone.">
        <Controller
          control={control}
          name="roles"
          render={({ field }) => (
            <Select
              {...field}
              id="step-roles"
              mode="multiple"
              className="w-full"
              placeholder="Everyone"
              options={roles.data?.map((r) => ({ value: r.key ?? r.id ?? '', label: r.name }))}
            />
          )}
        />
      </FormField>
      <FormField label="Active" htmlFor="step-enabled">
        <Controller
          control={control}
          name="enabled"
          render={({ field }) => <Switch id="step-enabled" checked={field.value} onChange={field.onChange} />}
        />
      </FormField>
      <Button variant="primary" type="submit" loading={isPending}>
        Save
      </Button>
    </form>
  );
}

export default SecondStepForm;
