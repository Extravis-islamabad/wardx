import { zodResolver } from '@hookform/resolvers/zod';
import { Input, Modal, Switch } from 'antd';
import { useEffect } from 'react';
import { Controller, useForm, useWatch } from 'react-hook-form';
import { Box, Button, FormField, ModalFooter, ModalTitle } from '@/components';
import { useSaveSafe } from '@/features/safes/hooks';
import { safeFormSchema, safeFormValuesFrom, type SafeFormValues } from '@/features/safes/schemas/safeSchema';
import type { Safe } from '@/services/safes-services';
import { FolderSelect } from './FolderSelect';
import { notify } from '@/utils/notify';

interface SafeFormModalProps {
  open: boolean;
  /** When set, the modal edits this folder; otherwise it creates one. */
  safe?: Safe | null;
  /** A new folder starts inside this one. */
  parentId?: string | null;
  onClose: () => void;
}

export function SafeFormModal({ open, safe, parentId, onClose }: SafeFormModalProps) {
  const { mutateAsync: saveSafe, isPending } = useSaveSafe();
  const {
    control,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<SafeFormValues>({ resolver: zodResolver(safeFormSchema), defaultValues: safeFormValuesFrom(safe, parentId) });
  const inside = useWatch({ control, name: 'parent_id' });

  useEffect(() => {
    if (open) reset(safeFormValuesFrom(safe, parentId));
  }, [open, safe, parentId, reset]);

  const onSubmit = async (values: SafeFormValues) => {
    try {
      const { parent_id, inherit_permissions, inherit_policy, ...rest } = values;
      const payload = { ...rest, description: values.description || null };
      // Editing never moves a folder; that has its own dialog and checks.
      await saveSafe({
        id: safe?.id,
        payload: safe
          ? payload
          : {
              ...payload,
              parent_id,
              inherit_permissions: !!parent_id && inherit_permissions,
              inherit_policy: !!parent_id && inherit_policy,
            },
      });
      notify.success(safe ? 'Folder updated' : 'Folder created');
      onClose();
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  return (
    <Modal
      open={open}
      title={<ModalTitle>{safe ? `Edit ${safe.name}` : 'New folder'}</ModalTitle>}
      onCancel={onClose}
      footer={null}
      destroyOnHidden
    >
      <Box className="px-2 border-0">
        <FormField label="Name" htmlFor="safe-name" required error={errors.name?.message}>
          <Controller
            control={control}
            name="name"
            render={({ field }) => (
              <Input {...field} id="safe-name" autoComplete="off" status={errors.name ? 'error' : undefined} />
            )}
          />
        </FormField>
        {!safe && (
          <>
            <FormField label="Inside" htmlFor="safe-parent" hint="Leave empty for the top level">
              <Controller
                control={control}
                name="parent_id"
                render={({ field }) => (
                  <FolderSelect
                    id="safe-parent"
                    value={field.value}
                    onChange={field.onChange}
                    placeholder="Top level"
                    allowClear
                  />
                )}
              />
            </FormField>
            {inside && (
              <div className="grid grid-cols-1 gap-x-4 md:grid-cols-2">
                <FormField label="Share members with the folder above" htmlFor="safe-inherit">
                  <Controller
                    control={control}
                    name="inherit_permissions"
                    render={({ field }) => <Switch id="safe-inherit" checked={field.value} onChange={field.onChange} />}
                  />
                </FormField>
                <FormField
                  label="Use the policies of the folder above"
                  htmlFor="safe-inherit-policy"
                  hint="Approval, rotation and application access."
                >
                  <Controller
                    control={control}
                    name="inherit_policy"
                    render={({ field }) => (
                      <Switch id="safe-inherit-policy" checked={field.value} onChange={field.onChange} />
                    )}
                  />
                </FormField>
              </div>
            )}
          </>
        )}
        <FormField label="Description" htmlFor="safe-description" error={errors.description?.message}>
          <Controller
            control={control}
            name="description"
            render={({ field }) => <Input.TextArea {...field} id="safe-description" rows={2} />}
          />
        </FormField>
        <FormField
          label="Active"
          htmlFor="safe-active"
          hint="An inactive folder keeps its members, but nobody uses, retrieves or edits its credentials."
        >
          <Controller
            control={control}
            name="is_active"
            render={({ field }) => <Switch id="safe-active" checked={field.value} onChange={field.onChange} />}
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

export default SafeFormModal;
