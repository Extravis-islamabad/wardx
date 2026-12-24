import { zodResolver } from '@hookform/resolvers/zod';
import { Input, Modal, Select } from 'antd';
import { useEffect } from 'react';
import { Controller, useForm } from 'react-hook-form';
import { Box, Button, FormField, ModalFooter, ModalTitle } from '@/components';
import { SECRET_TYPES } from '@/constants/enums/inventory';
import { useSaveTemplate } from '@/features/templates/hooks';
import {
  templateFormSchema,
  templateFormValues,
  templatePayload,
  type TemplateFormValues,
} from '@/features/templates/templateSchema';
import type { SecretTemplate } from '@/services/inventory-services';
import { notify } from '@/utils/notify';
import { TemplateFieldsEditor } from './TemplateFieldsEditor';

interface TemplateFormModalProps {
  open: boolean;
  template: SecretTemplate | null;
  onClose: () => void;
}

export function TemplateFormModal({ open, template, onClose }: TemplateFormModalProps) {
  const { mutateAsync: save, isPending } = useSaveTemplate();
  const {
    control,
    handleSubmit,
    reset,
    setValue,
    formState: { errors },
  } = useForm<TemplateFormValues>({
    resolver: zodResolver(templateFormSchema),
    defaultValues: templateFormValues(null),
  });

  useEffect(() => {
    if (open) reset(templateFormValues(template));
  }, [open, template, reset]);

  const onSubmit = async (values: TemplateFormValues) => {
    try {
      await save({ id: template?.id ?? null, payload: templatePayload(values) });
      notify.success(template ? 'Template saved' : 'Template created');
      onClose();
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  return (
    <Modal
      open={open}
      width={760}
      title={<ModalTitle>{template ? `Edit ${template.name}` : 'New template'}</ModalTitle>}
      onCancel={onClose}
      footer={null}
      destroyOnHidden
    >
      <Box className="border-0 px-2">
        <div className="grid grid-cols-1 gap-x-3 md:grid-cols-2">
          <FormField label="Name" htmlFor="template-name" required error={errors.name?.message}>
            <Controller
              control={control}
              name="name"
              render={({ field }) => <Input {...field} id="template-name" status={errors.name ? 'error' : undefined} />}
            />
          </FormField>
          <FormField
            label="Main secret"
            htmlFor="template-secret-type"
            hint={template?.account_count ? 'Fixed while credentials use this type' : undefined}
          >
            <Controller
              control={control}
              name="secret_type"
              render={({ field }) => (
                <Select
                  {...field}
                  id="template-secret-type"
                  className="w-full"
                  options={SECRET_TYPES}
                  disabled={!!template?.account_count}
                />
              )}
            />
          </FormField>
        </div>
        <FormField label="Description" htmlFor="template-description" error={errors.description?.message}>
          <Controller
            control={control}
            name="description"
            render={({ field }) => <Input {...field} id="template-description" />}
          />
        </FormField>
        <FormField
          label="Extra fields"
          hint="Every credential already has a user name, its main secret and a description."
          error={errors.fields?.message ?? errors.fields?.root?.message}
        >
          <TemplateFieldsEditor control={control} errors={errors} setValue={setValue} />
        </FormField>
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" size="small" loading={isPending} onClick={handleSubmit(onSubmit)}>
            {template ? 'Save template' : 'Create template'}
          </Button>
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default TemplateFormModal;
