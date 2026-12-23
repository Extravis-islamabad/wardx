import { zodResolver } from '@hookform/resolvers/zod';
import { Input, Modal, Select } from 'antd';
import { useEffect, useState } from 'react';
import { Controller, useForm } from 'react-hook-form';
import { Box, Button, FormField, ModalFooter, ModalTitle } from '@/components';
import { useSaveNetwork, useUsers } from '@/features/identity/hooks';
import { roleChoiceOptions } from '@/features/identity/roleChoice';
import {
  networkFormSchema,
  networkFormValues,
  networkPayload,
  type NetworkFormValues,
} from '@/features/identity/schemas/networkSchema';
import type { RoleInfo, SignInNetwork } from '@/services/identity-services';
import { notify } from '@/utils/notify';

interface NetworkFormModalProps {
  open: boolean;
  network: SignInNetwork | null;
  roles: RoleInfo[] | undefined;
  yourAddress: string | null;
  onClose: () => void;
}

export function NetworkFormModal({ open, network, roles, yourAddress, onClose }: NetworkFormModalProps) {
  const { mutateAsync: save, isPending } = useSaveNetwork();
  const [search, setSearch] = useState('');
  const people = useUsers({ page: 1, page_size: 20, search: search || undefined }, { enabled: open });
  const {
    control,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<NetworkFormValues>({
    resolver: zodResolver(networkFormSchema),
    defaultValues: networkFormValues(null),
  });

  useEffect(() => {
    if (open) reset(networkFormValues(network, roles));
  }, [open, network, roles, reset]);

  const found = people.data?.data.map((u) => ({ value: u.id, label: u.username })) ?? [];
  const chosen = network?.users.map((u) => ({ value: u.id, label: u.username })) ?? [];
  // Someone already covered keeps their name even when the search does not return them.
  const userOptions = search ? found : [...chosen, ...found.filter((f) => !chosen.some((c) => c.value === f.value))];

  const onSubmit = async (values: NetworkFormValues) => {
    try {
      await save({ id: network?.id ?? null, payload: networkPayload(values) });
      notify.success(network ? 'Network saved' : 'Network added');
      onClose();
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  return (
    <Modal
      open={open}
      width={600}
      title={<ModalTitle>{network ? `Edit ${network.name}` : 'New sign-in network'}</ModalTitle>}
      onCancel={onClose}
      footer={null}
      destroyOnHidden
    >
      <Box className="border-0 px-2">
        <FormField label="Name" htmlFor="network-name" required error={errors.name?.message}>
          <Controller
            control={control}
            name="name"
            render={({ field }) => (
              <Input {...field} id="network-name" placeholder="Head office" status={errors.name ? 'error' : undefined} />
            )}
          />
        </FormField>
        <FormField
          label="Addresses and ranges"
          htmlFor="network-cidrs"
          required
          error={errors.cidrs?.message}
          hint={`Press Enter after each, like 10.1.0.0/16.${yourAddress ? ` You are at ${yourAddress}.` : ''}`}
        >
          <Controller
            control={control}
            name="cidrs"
            render={({ field }) => (
              <Select
                {...field}
                id="network-cidrs"
                mode="tags"
                open={false}
                suffixIcon={null}
                tokenSeparators={[',', ' ', '\n']}
                className="w-full"
                status={errors.cidrs ? 'error' : undefined}
              />
            )}
          />
        </FormField>
        <FormField label="Roles" htmlFor="network-roles" error={errors.roles?.message}>
          <Controller
            control={control}
            name="roles"
            render={({ field }) => (
              <Select
                {...field}
                id="network-roles"
                mode="multiple"
                optionFilterProp="label"
                className="w-full"
                options={roleChoiceOptions(roles)}
                status={errors.roles ? 'error' : undefined}
              />
            )}
          />
        </FormField>
        <FormField label="People" htmlFor="network-users" hint="On top of the roles above">
          <Controller
            control={control}
            name="users"
            render={({ field }) => (
              <Select
                {...field}
                id="network-users"
                mode="multiple"
                className="w-full"
                filterOption={false}
                onSearch={setSearch}
                loading={people.isFetching}
                options={userOptions}
              />
            )}
          />
        </FormField>
        <FormField label="Description" htmlFor="network-description" error={errors.description?.message}>
          <Controller
            control={control}
            name="description"
            render={({ field }) => <Input {...field} id="network-description" />}
          />
        </FormField>
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" size="small" loading={isPending} onClick={handleSubmit(onSubmit)}>
            {network ? 'Save network' : 'Add network'}
          </Button>
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default NetworkFormModal;
