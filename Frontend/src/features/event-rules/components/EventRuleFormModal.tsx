import { zodResolver } from '@hookform/resolvers/zod';
import { Input, Modal, Segmented, Select, Switch } from 'antd';
import { useEffect } from 'react';
import { Controller, useForm } from 'react-hook-form';
import { Box, Button, FormField, ModalFooter, ModalTitle } from '@/components';
import { useSaveEventRule } from '@/features/event-rules/hooks';
import {
  EVENT_OPTIONS,
  OUTCOMES,
  eventRuleFormSchema,
  eventRuleFormValues,
  eventRulePayload,
  type EventRuleFormValues,
} from '@/features/event-rules/schemas/eventRuleSchemas';
import { useReaders } from '@/features/reports/hooks';
import { FolderSelect } from '@/features/safes/components/FolderSelect';
import type { EventRule } from '@/services/event-rules-services';
import { notify } from '@/utils/notify';

interface EventRuleFormModalProps {
  open: boolean;
  rule: EventRule | null;
  onClose: () => void;
}

export function EventRuleFormModal({ open, rule, onClose }: EventRuleFormModalProps) {
  const { mutateAsync: save, isPending } = useSaveEventRule();
  const readers = useReaders(open);
  const {
    control,
    handleSubmit,
    reset,
    watch,
    formState: { errors },
  } = useForm<EventRuleFormValues>({
    resolver: zodResolver(eventRuleFormSchema),
    defaultValues: eventRuleFormValues(null),
  });
  const webhook = watch('webhook');

  useEffect(() => {
    if (open) reset(eventRuleFormValues(rule));
  }, [open, rule, reset]);

  const onSubmit = async (values: EventRuleFormValues) => {
    try {
      await save({ id: rule?.id ?? null, payload: eventRulePayload(values) });
      notify.success(rule ? 'Rule saved' : 'Rule added');
      onClose();
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  const toggle = (name: 'webhook' | 'change_password' | 'enabled', label: string, hint?: string) => (
    <FormField label={label} htmlFor={`event-${name}`} hint={hint}>
      <Controller
        control={control}
        name={name}
        render={({ field }) => <Switch id={`event-${name}`} checked={field.value} onChange={field.onChange} />}
      />
    </FormField>
  );

  return (
    <Modal
      open={open}
      width={640}
      title={<ModalTitle>{rule ? `Edit ${rule.name}` : 'New automation rule'}</ModalTitle>}
      onCancel={onClose}
      footer={null}
      destroyOnHidden
    >
      <Box className="border-0 px-2">
        <FormField label="Name" htmlFor="event-name" required error={errors.name?.message}>
          <Controller
            control={control}
            name="name"
            render={({ field }) => (
              <Input
                {...field}
                id="event-name"
                placeholder="Emergency access"
                status={errors.name ? 'error' : undefined}
              />
            )}
          />
        </FormField>
        <FormField
          label="When this happens"
          htmlFor="event-actions"
          required
          error={errors.actions?.message ?? errors.actions?.find?.((e) => e)?.message}
          hint="Or type an action code from the activity log. session.* means everything about sessions."
        >
          <Controller
            control={control}
            name="actions"
            render={({ field }) => (
              <Select
                {...field}
                id="event-actions"
                mode="tags"
                className="w-full"
                options={EVENT_OPTIONS}
                showSearch={{ optionFilterProp: 'label' }}
                status={errors.actions ? 'error' : undefined}
              />
            )}
          />
        </FormField>
        <div className="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
          <FormField label="Result" htmlFor="event-outcome">
            <Controller
              control={control}
              name="outcome"
              render={({ field }) => (
                <Segmented id="event-outcome" value={field.value} onChange={field.onChange} options={OUTCOMES} />
              )}
            />
          </FormField>
          <FormField label="In folder" htmlFor="event-folder" hint="With the folders below it">
            <Controller
              control={control}
              name="safe_id"
              render={({ field }) => (
                <FolderSelect
                  id="event-folder"
                  value={field.value}
                  onChange={field.onChange}
                  placeholder="Anywhere"
                  allowClear
                />
              )}
            />
          </FormField>
        </div>
        <FormField
          label="Tell these people"
          htmlFor="event-recipients"
          error={errors.recipients?.message}
          hint="In PAMX. Only people who may see the activity log."
        >
          <Controller
            control={control}
            name="recipients"
            render={({ field }) => (
              <Select
                {...field}
                id="event-recipients"
                mode="multiple"
                className="w-full"
                loading={readers.isFetching}
                placeholder="Nobody"
                options={readers.data?.map((r) => ({ value: r.id, label: r.name }))}
                showSearch={{ optionFilterProp: 'label' }}
                status={errors.recipients ? 'error' : undefined}
              />
            )}
          />
        </FormField>
        {toggle('webhook', 'Call a web address')}
        {webhook && (
          <FormField
            label="Address"
            htmlFor="event-webhook_url"
            error={errors.webhook_url?.message}
            hint={
              rule?.webhook_host
                ? `Now one at ${rule.webhook_host}. Leave empty to keep it.`
                : 'PAMX posts the events there as JSON. The address is stored encrypted.'
            }
          >
            <Controller
              control={control}
              name="webhook_url"
              render={({ field }) => (
                <Input
                  {...field}
                  id="event-webhook_url"
                  autoComplete="off"
                  placeholder="https://hooks.example.com/pamx"
                  status={errors.webhook_url ? 'error' : undefined}
                />
              )}
            />
          </FormField>
        )}
        {toggle(
          'change_password',
          "Change the credential's password",
          'Needs password rotation to be allowed on the asset, and your "manage credentials" right on its folder.',
        )}
        {toggle('enabled', 'Active')}
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" size="small" loading={isPending} onClick={handleSubmit(onSubmit)}>
            {rule ? 'Save rule' : 'Add rule'}
          </Button>
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default EventRuleFormModal;
