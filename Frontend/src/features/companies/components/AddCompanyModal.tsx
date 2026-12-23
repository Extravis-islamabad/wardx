import { zodResolver } from '@hookform/resolvers/zod';
import { Input, Modal } from 'antd';
import { useEffect } from 'react';
import { Controller, useForm } from 'react-hook-form';
import { Box, Button, FormField, ModalFooter, ModalTitle } from '@/components';
import { useAddCompany } from '@/features/companies/hooks';
import { companyFormDefaults, companyFormSchema, type CompanyFormValues } from '@/features/companies/companySchema';
import { notify } from '@/utils/notify';

/** Adds a company: PAMX creates its database and its first administrator. */
export function AddCompanyModal({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { mutateAsync: add, isPending } = useAddCompany();
  const {
    control,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<CompanyFormValues>({ resolver: zodResolver(companyFormSchema), defaultValues: companyFormDefaults });

  useEffect(() => {
    if (open) reset(companyFormDefaults);
  }, [open, reset]);

  const onSubmit = async (values: CompanyFormValues) => {
    try {
      await add(values);
      notify.success(`${values.name} is ready`);
      onClose();
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  return (
    <Modal open={open} title={<ModalTitle>Add company</ModalTitle>} onCancel={onClose} footer={null} destroyOnHidden>
      <Box className="px-2 border-0">
        <FormField label="Company name" htmlFor="company-name" required error={errors.name?.message}>
          <Controller
            control={control}
            name="name"
            render={({ field }) => (
              <Input {...field} id="company-name" autoComplete="off" status={errors.name ? 'error' : undefined} />
            )}
          />
        </FormField>
        <FormField
          label="Code"
          htmlFor="company-code"
          required
          hint="Its people type this to sign in. It cannot be changed later."
          error={errors.code?.message}
        >
          <Controller
            control={control}
            name="code"
            render={({ field }) => (
              <Input
                {...field}
                id="company-code"
                autoComplete="off"
                placeholder="acme"
                status={errors.code ? 'error' : undefined}
              />
            )}
          />
        </FormField>
        <FormField
          label="First administrator's username"
          htmlFor="company-admin"
          required
          error={errors.admin_username?.message}
        >
          <Controller
            control={control}
            name="admin_username"
            render={({ field }) => (
              <Input
                {...field}
                id="company-admin"
                autoComplete="off"
                status={errors.admin_username ? 'error' : undefined}
              />
            )}
          />
        </FormField>
        <FormField
          label="Their initial password"
          htmlFor="company-password"
          required
          error={errors.admin_password?.message}
        >
          <Controller
            control={control}
            name="admin_password"
            render={({ field }) => (
              <Input.Password
                {...field}
                id="company-password"
                autoComplete="new-password"
                status={errors.admin_password ? 'error' : undefined}
              />
            )}
          />
        </FormField>
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" size="small" loading={isPending} onClick={handleSubmit(onSubmit)}>
            Add company
          </Button>
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default AddCompanyModal;
