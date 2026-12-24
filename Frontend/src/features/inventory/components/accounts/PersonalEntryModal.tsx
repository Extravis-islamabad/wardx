import { zodResolver } from '@hookform/resolvers/zod';
import { Input, Modal } from 'antd';
import { useEffect } from 'react';
import { Controller, useForm } from 'react-hook-form';
import { z } from 'zod';
import { Box, Button, FormField, ModalFooter, ModalTitle, Text } from '@/components';
import { useSavePersonalEntry } from '@/features/inventory/hooks';
import type { Account } from '@/services/inventory-services';
import { notify } from '@/utils/notify';

const schema = z.object({
  name: z.string().trim().min(1, 'Give it a name').max(255),
  address: z.string().trim().max(255),
  username: z.string().trim().min(1, 'Enter the user name').max(255),
  secret: z.string().max(16384),
  description: z.string().max(2000),
});
type Values = z.infer<typeof schema>;

const valuesOf = (account?: Account | null): Values => ({
  name: account?.target.name ?? '',
  address: account?.target.address ?? '',
  username: account?.username ?? '',
  secret: '',
  description: account?.description ?? '',
});

interface PersonalEntryModalProps {
  open: boolean;
  /** Left out: a new entry. */
  account?: Account | null;
  onClose: () => void;
}

/** A password in the user's own folder. */
export function PersonalEntryModal({ open, account, onClose }: PersonalEntryModalProps) {
  const { mutateAsync: save, isPending } = useSavePersonalEntry();
  const {
    control,
    handleSubmit,
    reset,
    setError,
    formState: { errors },
  } = useForm<Values>({ resolver: zodResolver(schema), defaultValues: valuesOf() });

  useEffect(() => {
    if (open) reset(valuesOf(account));
  }, [open, account, reset]);

  const onSubmit = async ({ secret, description, ...rest }: Values) => {
    if (!account && !secret) {
      setError('secret', { message: 'Enter the password' });
      return;
    }
    try {
      await save({
        id: account?.id,
        payload: { ...rest, description: description || null, ...(secret ? { secret } : {}) },
      });
      notify.success(account ? 'Password saved' : 'Password added to your folder');
      onClose();
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  const text = (name: 'name' | 'address' | 'username', label: string, placeholder?: string) => (
    <FormField label={label} htmlFor={`personal-${name}`} error={errors[name]?.message}>
      <Controller
        control={control}
        name={name}
        render={({ field }) => (
          <Input {...field} id={`personal-${name}`} placeholder={placeholder} autoComplete="off" />
        )}
      />
    </FormField>
  );

  return (
    <Modal
      open={open}
      title={<ModalTitle>{account ? 'Edit password' : 'Add a password'}</ModalTitle>}
      onCancel={onClose}
      footer={null}
      destroyOnHidden
    >
      <Box className="px-2 border-0">
        <Text variant="caption" className="mb-3">
          Only you can see it. In an emergency an administrator can break glass, which is recorded.
        </Text>
        {text('name', 'Name', 'Company mail')}
        {text('address', 'Used at (optional)', 'mail.example.com')}
        {text('username', 'User name')}
        <FormField
          label={account ? 'New password (empty keeps the current one)' : 'Password'}
          htmlFor="personal-secret"
          error={errors.secret?.message}
        >
          <Controller
            control={control}
            name="secret"
            render={({ field }) => <Input.Password {...field} id="personal-secret" autoComplete="new-password" />}
          />
        </FormField>
        <FormField label="Note (optional)" htmlFor="personal-description" error={errors.description?.message}>
          <Controller
            control={control}
            name="description"
            render={({ field }) => <Input.TextArea {...field} id="personal-description" rows={2} />}
          />
        </FormField>
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" size="small" loading={isPending} onClick={handleSubmit(onSubmit)}>
            Save
          </Button>
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default PersonalEntryModal;
