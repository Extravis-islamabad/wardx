import { zodResolver } from '@hookform/resolvers/zod';
import { Input, Modal, Segmented, Select } from 'antd';
import { useEffect, useState } from 'react';
import { Controller, useForm } from 'react-hook-form';
import { Box, Button, FormField, ModalFooter, ModalTitle } from '@/components';
import { useSaveSource } from '@/features/discovery/hooks';
import {
  SCAN_PORTS,
  SCHEDULES,
  sourceFormSchema,
  sourceFormValues,
  sourcePayload,
  type SourceFormValues,
} from '@/features/discovery/schemas/discoverySchemas';
import { SiteSelect } from '@/features/inventory/components';
import { useAccounts } from '@/features/inventory/hooks';
import type { Source } from '@/services/discovery-services';
import { notify } from '@/utils/notify';

interface SourceFormModalProps {
  open: boolean;
  source: Source | null;
  onClose: () => void;
}

const KINDS = [
  { value: 'network', label: 'Systems on a network' },
  { value: 'accounts', label: 'Logins on a system' },
];

export function SourceFormModal({ open, source, onClose }: SourceFormModalProps) {
  const { mutateAsync: save, isPending } = useSaveSource();
  const [search, setSearch] = useState('');
  const accounts = useAccounts({ page: 1, page_size: 20, search: search || undefined });
  const {
    control,
    handleSubmit,
    reset,
    watch,
    formState: { errors },
  } = useForm<SourceFormValues>({ resolver: zodResolver(sourceFormSchema), defaultValues: sourceFormValues(null) });
  const kind = watch('kind');

  useEffect(() => {
    if (open) reset(sourceFormValues(source));
  }, [open, source, reset]);

  const options = (accounts.data?.data ?? [])
    .filter((a) => a.secret_type === 'password' || a.secret_type === 'api_key' || (a.secret_type === 'ssh_key' && a.target.platform === 'linux'))
    .map((a) => ({ value: a.id, label: `${a.username} on ${a.target.name}` }));
  if (source?.account_id && !search && !options.some((o) => o.value === source.account_id))
    options.unshift({ value: source.account_id, label: source.account_label ?? '' });

  const onSubmit = async (values: SourceFormValues) => {
    try {
      await save({ id: source?.id ?? null, payload: sourcePayload(values) });
      notify.success(source ? 'Source saved' : 'Source added');
      onClose();
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  return (
    <Modal
      open={open}
      width={600}
      title={<ModalTitle>{source ? `Edit ${source.name}` : 'New source'}</ModalTitle>}
      onCancel={onClose}
      footer={null}
      destroyOnHidden
    >
      <Box className="border-0 px-2">
        <FormField label="Look for" htmlFor="source-kind">
          <Controller
            control={control}
            name="kind"
            render={({ field }) => (
              <Segmented id="source-kind" value={field.value} onChange={field.onChange} options={KINDS} />
            )}
          />
        </FormField>
        <FormField label="Name" htmlFor="source-name" required error={errors.name?.message}>
          <Controller
            control={control}
            name="name"
            render={({ field }) => (
              <Input
                {...field}
                id="source-name"
                placeholder={kind === 'network' ? 'Server room' : 'Head office domain'}
                status={errors.name ? 'error' : undefined}
              />
            )}
          />
        </FormField>
        {kind === 'network' ? (
          <>
            <FormField label="Remote network" htmlFor="source-site">
              <Controller
                control={control}
                name="site_id"
                render={({ field }) => <SiteSelect id="source-site" value={field.value} onChange={field.onChange} />}
              />
            </FormField>
            <FormField
              label="Addresses and ranges"
              htmlFor="source-cidrs"
              required
              error={errors.cidrs?.message}
              hint="Press Enter after each, like 10.1.0.0/24. Up to 2048 addresses."
            >
              <Controller
                control={control}
                name="cidrs"
                render={({ field }) => (
                  <Select
                    {...field}
                    id="source-cidrs"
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
            <FormField
              label="Ports"
              htmlFor="source-ports"
              required
              error={errors.ports?.message}
              hint="PAMX only sees whether they answer. It does not log in."
            >
              <Controller
                control={control}
                name="ports"
                render={({ field }) => (
                  <Select
                    {...field}
                    id="source-ports"
                    mode="multiple"
                    className="w-full"
                    options={SCAN_PORTS}
                    status={errors.ports ? 'error' : undefined}
                  />
                )}
              />
            </FormField>
          </>
        ) : (
          <FormField
            label="Log in with"
            htmlFor="source-account"
            required
            error={errors.account_id?.message}
            hint="PAMX lists the logins on this credential's system. On a domain controller, also the domain's computers. Works with Linux, Windows, Active Directory, databases, network devices, AWS, Google Cloud, and change scripts that list logins."
          >
            <Controller
              control={control}
              name="account_id"
              render={({ field }) => (
                <Select
                  {...field}
                  id="source-account"
                  className="w-full"
                  showSearch={{ filterOption: false, onSearch: setSearch }}
                  loading={accounts.isFetching}
                  placeholder="Search logins"
                  options={options}
                  status={errors.account_id ? 'error' : undefined}
                />
              )}
            />
          </FormField>
        )}
        <FormField label="Repeat" htmlFor="source-interval">
          <Controller
            control={control}
            name="interval_hours"
            render={({ field }) => (
              <Select {...field} id="source-interval" className="w-full" options={SCHEDULES} />
            )}
          />
        </FormField>
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" size="small" loading={isPending} onClick={handleSubmit(onSubmit)}>
            {source ? 'Save source' : 'Add source'}
          </Button>
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default SourceFormModal;
