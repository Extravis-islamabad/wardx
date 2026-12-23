import { zodResolver } from '@hookform/resolvers/zod';
import { Checkbox, Input, Modal } from 'antd';
import { useEffect } from 'react';
import { Controller, useForm } from 'react-hook-form';
import { Box, Button, FormField, ModalFooter, ModalTitle } from '@/components';
import { useSaveRole } from '@/features/identity/hooks';
import { roleFormDefaults, roleFormSchema, type RoleFormValues } from '@/features/identity/schemas/roleSchema';
import type { RoleInfo } from '@/services/identity-services';
import { notify } from '@/utils/notify';
import { PermissionPicker } from './PermissionPicker';

interface RoleFormModalProps {
  open: boolean;
  /** The custom role to edit, a role to start from (`id` null), or nothing for a blank one. */
  role: RoleInfo | null;
  onClose: () => void;
}

const valuesOf = (role: RoleInfo | null): RoleFormValues =>
  role
    ? {
        name: role.id ? role.name : '',
        description: role.id ? (role.description ?? '') : '',
        permissions: role.permissions,
        requires_mfa: role.requires_mfa,
      }
    : roleFormDefaults;

/** `profile.self` is everyone's; these two stay with administrators. The picker offers none of them. */
const NOT_OFFERED = ['profile.self', 'roles.manage', 'directory.manage'];

export function RoleFormModal({ open, role, onClose }: RoleFormModalProps) {
  const { mutateAsync: save, isPending } = useSaveRole();
  const {
    control,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<RoleFormValues>({ resolver: zodResolver(roleFormSchema), defaultValues: roleFormDefaults });

  useEffect(() => {
    if (open) {
      const values = valuesOf(role);
      reset({ ...values, permissions: values.permissions.filter((p) => !NOT_OFFERED.includes(p)) });
    }
  }, [open, role, reset]);

  const onSubmit = async (values: RoleFormValues) => {
    try {
      await save({ id: role?.id ?? null, payload: { ...values, description: values.description || null } });
      notify.success(role?.id ? 'Role saved. It applies to its people now.' : 'Role created');
      onClose();
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  return (
    <Modal
      open={open}
      width={820}
      title={<ModalTitle>{role?.id ? `Edit ${role.name}` : 'New role'}</ModalTitle>}
      onCancel={onClose}
      footer={null}
      destroyOnHidden
    >
      <Box className="border-0 px-2">
        <div className="grid grid-cols-1 gap-x-3 md:grid-cols-2">
          <FormField label="Name" htmlFor="role-name" required error={errors.name?.message}>
            <Controller
              control={control}
              name="name"
              render={({ field }) => <Input {...field} id="role-name" status={errors.name ? 'error' : undefined} />}
            />
          </FormField>
          <FormField label="Description" htmlFor="role-description" error={errors.description?.message}>
            <Controller
              control={control}
              name="description"
              render={({ field }) => <Input {...field} id="role-description" />}
            />
          </FormField>
        </div>
        <FormField label="What this role allows" error={errors.permissions?.message}>
          <Controller
            control={control}
            name="permissions"
            render={({ field }) => <PermissionPicker value={field.value} onChange={field.onChange} />}
          />
        </FormField>
        <Controller
          control={control}
          name="requires_mfa"
          render={({ field }) => (
            <Checkbox checked={field.value} onChange={(e) => field.onChange(e.target.checked)}>
              Require multi-factor sign-in
            </Checkbox>
          )}
        />
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" size="small" loading={isPending} onClick={handleSubmit(onSubmit)}>
            {role?.id ? 'Save role' : 'Create role'}
          </Button>
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default RoleFormModal;
