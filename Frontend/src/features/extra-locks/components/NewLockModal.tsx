import { zodResolver } from '@hookform/resolvers/zod';
import { Input, Modal } from 'antd';
import { useEffect } from 'react';
import { Controller, useForm } from 'react-hook-form';
import { Box, Button, FormField, ModalFooter, ModalTitle } from '@/components';
import { useCreateLock } from '@/features/extra-locks/hooks';
import { newLockDefaults, newLockSchema, type NewLockValues } from '@/features/extra-locks/schemas/extraLockSchema';
import { notify } from '@/utils/notify';
import { LockPasswordInput } from './LockPasswordInput';

export function NewLockModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { mutateAsync: create, isPending } = useCreateLock();
  const {
    control,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<NewLockValues>({ resolver: zodResolver(newLockSchema), defaultValues: newLockDefaults });

  useEffect(() => {
    if (open) reset(newLockDefaults);
  }, [open, reset]);

  const onSubmit = async ({ description, ...values }: NewLockValues) => {
    try {
      await create({ ...values, description: description.trim() || undefined });
      notify.success('Lock made. Let a second person in, in case you forget your password');
      onClose();
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  return (
    <Modal open={open} title={<ModalTitle>New extra lock</ModalTitle>} onCancel={onClose} footer={null} destroyOnHidden>
      <Box className="border-0 px-2">
        <FormField label="Name" htmlFor="new-lock-name" required error={errors.name?.message}>
          <Controller
            control={control}
            name="name"
            render={({ field }) => (
              <Input
                {...field}
                id="new-lock-name"
                placeholder="Board and finance"
                status={errors.name ? 'error' : undefined}
              />
            )}
          />
        </FormField>
        <FormField label="Description" htmlFor="new-lock-description" error={errors.description?.message}>
          <Controller
            control={control}
            name="description"
            render={({ field }) => <Input {...field} id="new-lock-description" />}
          />
        </FormField>
        <FormField
          label="Your lock password"
          htmlFor="new-lock-password"
          required
          hint="You are the first who can open it"
          error={errors.password?.message}
        >
          <Controller
            control={control}
            name="password"
            render={({ field }) => (
              <LockPasswordInput {...field} id="new-lock-password" status={errors.password ? 'error' : undefined} />
            )}
          />
        </FormField>
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" size="small" loading={isPending} onClick={handleSubmit(onSubmit)}>
            Make lock
          </Button>
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default NewLockModal;
