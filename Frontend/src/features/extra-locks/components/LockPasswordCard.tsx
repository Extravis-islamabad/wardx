import { zodResolver } from '@hookform/resolvers/zod';
import { Popconfirm } from 'antd';
import { useEffect } from 'react';
import { Controller, useForm } from 'react-hook-form';
import { Button, FormField, SectionCard, Text } from '@/components';
import { useForgetLockPassword, useHasLockPassword, useSetLockPassword } from '@/features/extra-locks/hooks';
import { lockPasswordSchema, type LockPasswordValues } from '@/features/extra-locks/schemas/extraLockSchema';
import { notify } from '@/utils/notify';
import { LockPasswordInput } from './LockPasswordInput';

const empty = (changing: boolean): LockPasswordValues => ({ changing, current: '', new: '', again: '' });

/** The person's own password for credentials with an extra lock. */
export function LockPasswordCard() {
  const present = useHasLockPassword();
  const { mutateAsync: save, isPending } = useSetLockPassword();
  const { mutateAsync: forget } = useForgetLockPassword();
  const has = present.data ?? false;
  const {
    control,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<LockPasswordValues>({ resolver: zodResolver(lockPasswordSchema), defaultValues: empty(false) });

  useEffect(() => reset(empty(has)), [has, reset]);

  const onSubmit = async (values: LockPasswordValues) => {
    try {
      await save({ new: values.new, current: has ? values.current : undefined });
      notify.success('Lock password saved');
      reset(empty(true));
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  const startAgain = async () => {
    try {
      await forget();
      notify.success('Set a new lock password, then ask to be let in again');
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  const field = (name: 'current' | 'new' | 'again', label: string) => (
    <FormField label={label} htmlFor={`lock-${name}`} required error={errors[name]?.message}>
      <Controller
        control={control}
        name={name}
        render={({ field: f }) => (
          <LockPasswordInput {...f} id={`lock-${name}`} status={errors[name] ? 'error' : undefined} />
        )}
      />
    </FormField>
  );

  return (
    <SectionCard title="Lock password" loading={present.isLoading} className="max-w-3xl">
      <Text variant="caption">
        For credentials with an extra lock. Choose another one than you sign in with. Nobody can reset it for you, not even
        an administrator.
      </Text>
      <div className="mt-3 max-w-sm">
        {has && field('current', 'Lock password so far')}
        {field('new', has ? 'New lock password' : 'Lock password')}
        {field('again', 'The same again')}
      </div>
      <div className="flex flex-wrap gap-2">
        <Button variant="primary" loading={isPending} onClick={handleSubmit(onSubmit)}>
          {has ? 'Change lock password' : 'Set lock password'}
        </Button>
        {has && (
          <Popconfirm
            title="Start again with a new lock password?"
            description="You can no longer open anything with an extra lock until one of its people lets you in again."
            okText="Start again"
            onConfirm={startAgain}
          >
            <Button variant="admin">I forgot it</Button>
          </Popconfirm>
        )}
      </div>
    </SectionCard>
  );
}

export default LockPasswordCard;
