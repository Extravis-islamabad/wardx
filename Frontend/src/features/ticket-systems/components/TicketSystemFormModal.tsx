import { zodResolver } from '@hookform/resolvers/zod';
import { Input, Modal, Segmented, Switch } from 'antd';
import { useEffect, type ReactNode } from 'react';
import { Controller, useForm } from 'react-hook-form';
import { Box, Button, FormField, ModalFooter, ModalTitle } from '@/components';
import { useRemedyForms, useSaveTicketSystem } from '@/features/ticket-systems/hooks';
import {
  KIND_OPTIONS,
  ticketSystemFormSchema,
  ticketSystemFormValues,
  ticketSystemPayload,
  type TicketSystemFormValues,
} from '@/features/ticket-systems/schemas/ticketSystemSchemas';
import type { TicketSystem } from '@/services/ticket-systems-services';
import { notify } from '@/utils/notify';
import { RemedyFormsField } from './RemedyFormsField';

interface TicketSystemFormModalProps {
  open: boolean;
  system: TicketSystem | null;
  onClose: () => void;
}

type TextName = 'name' | 'url' | 'username';
type SwitchName = 'enabled' | 'assigned_only' | 'write_notes' | 'own_forms';

export function TicketSystemFormModal({ open, system, onClose }: TicketSystemFormModalProps) {
  const { mutateAsync: save, isPending } = useSaveTicketSystem();
  const {
    control,
    getValues,
    handleSubmit,
    reset,
    setValue,
    watch,
    formState: { errors },
  } = useForm<TicketSystemFormValues>({
    resolver: zodResolver(ticketSystemFormSchema),
    defaultValues: ticketSystemFormValues(null),
  });
  const remedy = watch('kind') === 'remedy';
  const ownForms = watch('own_forms');
  const shipped = useRemedyForms(open && remedy);

  useEffect(() => {
    if (open) reset(ticketSystemFormValues(system));
  }, [open, system, reset]);

  // Start from the names BMC ships, so that only what differs has to be typed.
  useEffect(() => {
    if (ownForms && shipped.data && !getValues('forms').length)
      setValue(
        'forms',
        shipped.data.map((f) => ({ ...f, assignee_field: f.assignee_field ?? '' })),
      );
  }, [ownForms, shipped.data, getValues, setValue]);

  const onSubmit = async (values: TicketSystemFormValues) => {
    try {
      await save({ id: system?.id ?? null, payload: ticketSystemPayload(values) });
      notify.success(system ? 'Ticket system saved' : 'Ticket system added');
      onClose();
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  const text = (name: TextName, label: string, placeholder: string, hint?: ReactNode) => (
    <FormField label={label} htmlFor={`tickets-${name}`} required hint={hint} error={errors[name]?.message}>
      <Controller
        control={control}
        name={name}
        render={({ field }) => (
          <Input
            {...field}
            id={`tickets-${name}`}
            placeholder={placeholder}
            autoComplete="off"
            status={errors[name] ? 'error' : undefined}
          />
        )}
      />
    </FormField>
  );
  const toggle = (name: SwitchName, label: string, hint?: string) => (
    <FormField label={label} htmlFor={`tickets-${name}`} hint={hint}>
      <Controller
        control={control}
        name={name}
        render={({ field }) => <Switch id={`tickets-${name}`} checked={field.value} onChange={field.onChange} />}
      />
    </FormField>
  );

  return (
    <Modal
      open={open}
      width={640}
      title={<ModalTitle>{system ? `Edit ${system.name}` : 'New ticket system'}</ModalTitle>}
      onCancel={onClose}
      footer={null}
      destroyOnHidden
    >
      <Box className="border-0 px-2">
        <FormField label="System" htmlFor="tickets-kind">
          <Controller
            control={control}
            name="kind"
            render={({ field }) => (
              <Segmented id="tickets-kind" value={field.value} onChange={field.onChange} options={KIND_OPTIONS} />
            )}
          />
        </FormField>
        {text('name', 'Name', 'Service desk')}
        {text(
          'url',
          'Address',
          remedy ? 'https://remedy.example.com:8443' : 'https://example.service-now.com',
          remedy ? 'Of the AR System REST API, without /api.' : 'Of the instance, without /api.',
        )}
        <div className="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
          {text(
            'username',
            'User name',
            'pamx.integration',
            remedy
              ? 'Reads incidents and changes, and writes their work logs.'
              : 'Needs to read tasks and write work notes.',
          )}
          <FormField
            label="Password"
            htmlFor="tickets-password"
            required={!system}
            error={errors.password?.message}
            hint={
              system
                ? 'Leave empty to keep it. A new address or user name needs it again.'
                : 'Stored encrypted and never shown.'
            }
          >
            <Controller
              control={control}
              name="password"
              render={({ field }) => (
                <Input.Password
                  {...field}
                  id="tickets-password"
                  autoComplete="new-password"
                  status={errors.password ? 'error' : undefined}
                />
              )}
            />
          </FormField>
        </div>
        <FormField
          label="Certificate authority (optional)"
          htmlFor="tickets-ca"
          hint="PEM, for a server with a certificate of your own authority."
          error={errors.ca_pem?.message}
        >
          <Controller
            control={control}
            name="ca_pem"
            render={({ field }) => (
              <Input.TextArea
                {...field}
                id="tickets-ca"
                rows={2}
                className="font-mono"
                placeholder="-----BEGIN CERTIFICATE-----"
              />
            )}
          />
        </FormField>
        {toggle('assigned_only', 'Only the person the ticket is assigned to', 'Compared by user name or e-mail address.')}
        {toggle('write_notes', 'Write requests and decisions on the ticket')}
        {remedy && toggle('own_forms', 'Our forms or fields have other names')}
        {remedy && ownForms && <RemedyFormsField control={control} errors={errors} />}
        {toggle('enabled', 'Active', 'Off: tickets are only checked for their format.')}
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" size="small" loading={isPending} onClick={handleSubmit(onSubmit)}>
            {system ? 'Save system' : 'Add system'}
          </Button>
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default TicketSystemFormModal;
