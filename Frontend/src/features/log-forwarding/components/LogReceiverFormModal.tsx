import { zodResolver } from '@hookform/resolvers/zod';
import { Input, InputNumber, Modal, Segmented, Switch } from 'antd';
import { useEffect } from 'react';
import { Controller, useForm } from 'react-hook-form';
import { Box, Button, FormField, ModalFooter, ModalTitle } from '@/components';
import { useSaveLogReceiver } from '@/features/log-forwarding/hooks';
import {
  LOG_FORMATS,
  LOG_TRANSPORTS,
  USUAL_PORT,
  logReceiverPayload,
  logReceiverSchema,
  logReceiverValues,
  type LogReceiverValues,
} from '@/features/log-forwarding/schemas/logReceiverSchema';
import type { LogReceiver } from '@/services/log-receivers-services';
import { notify } from '@/utils/notify';

interface LogReceiverFormModalProps {
  open: boolean;
  receiver: LogReceiver | null;
  onClose: () => void;
}

export function LogReceiverFormModal({ open, receiver, onClose }: LogReceiverFormModalProps) {
  const { mutateAsync: save, isPending } = useSaveLogReceiver();
  const {
    control,
    handleSubmit,
    reset,
    setValue,
    getValues,
    watch,
    formState: { errors },
  } = useForm<LogReceiverValues>({ resolver: zodResolver(logReceiverSchema), defaultValues: logReceiverValues(null) });
  const transport = watch('transport');

  useEffect(() => {
    if (open) reset(logReceiverValues(receiver));
  }, [open, receiver, reset]);

  const onSubmit = async (values: LogReceiverValues) => {
    try {
      await save({ id: receiver?.id ?? null, payload: logReceiverPayload(values) });
      notify.success(receiver ? 'Log server saved' : 'Log server added');
      onClose();
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  const text = (name: 'name' | 'host', label: string, placeholder: string) => (
    <FormField label={label} htmlFor={`log-${name}`} required error={errors[name]?.message}>
      <Controller
        control={control}
        name={name}
        render={({ field }) => (
          <Input
            {...field}
            id={`log-${name}`}
            autoComplete="off"
            placeholder={placeholder}
            status={errors[name] ? 'error' : undefined}
          />
        )}
      />
    </FormField>
  );
  const toggle = (name: 'counted' | 'with_views' | 'from_start' | 'enabled', label: string, hint?: string) => (
    <FormField label={label} htmlFor={`log-${name}`} hint={hint}>
      <Controller
        control={control}
        name={name}
        render={({ field }) => <Switch id={`log-${name}`} checked={field.value} onChange={field.onChange} />}
      />
    </FormField>
  );

  return (
    <Modal
      open={open}
      width={640}
      title={<ModalTitle>{receiver ? `Edit ${receiver.name}` : 'New log server'}</ModalTitle>}
      onCancel={onClose}
      footer={null}
      destroyOnHidden
    >
      <Box className="border-0 px-2">
        {text('name', 'Name', 'Company SIEM')}
        <FormField
          label="Sent over"
          htmlFor="log-transport"
          hint={
            transport === 'tls'
              ? 'Encrypted, and the server proves who it is.'
              : transport === 'tcp'
                ? 'Not encrypted: only inside a network you trust.'
                : 'Not encrypted, and nobody notices when events get lost.'
          }
        >
          <Controller
            control={control}
            name="transport"
            render={({ field }) => (
              <Segmented
                id="log-transport"
                value={field.value}
                options={LOG_TRANSPORTS}
                onChange={(v) => {
                  const next = v as LogReceiverValues['transport'];
                  if (getValues('port') === USUAL_PORT[field.value]) setValue('port', USUAL_PORT[next]);
                  field.onChange(next);
                }}
              />
            )}
          />
        </FormField>
        <div className="grid grid-cols-1 gap-x-3 sm:grid-cols-[1fr_8rem]">
          {text('host', 'Address', 'siem.example.com')}
          <FormField label="Port" htmlFor="log-port" required error={errors.port?.message}>
            <Controller
              control={control}
              name="port"
              render={({ field }) => <InputNumber {...field} id="log-port" className="!w-full" min={1} max={65535} />}
            />
          </FormField>
        </div>
        <FormField
          label="Written as"
          htmlFor="log-format"
          hint="CEF for ArcSight, Microsoft Sentinel and most others, LEEF for IBM QRadar, JSON for Splunk, Elastic or your own."
        >
          <Controller
            control={control}
            name="format"
            render={({ field }) => (
              <Segmented id="log-format" value={field.value} onChange={field.onChange} options={LOG_FORMATS} />
            )}
          />
        </FormField>
        {transport === 'tls' && (
          <FormField
            label="Certificate authority (optional)"
            htmlFor="log-ca_pem"
            hint="For a server with a certificate of your own authority."
            error={errors.ca_pem?.message}
          >
            <Controller
              control={control}
              name="ca_pem"
              render={({ field }) => (
                <Input.TextArea
                  {...field}
                  id="log-ca_pem"
                  rows={3}
                  className="font-mono"
                  placeholder="-----BEGIN CERTIFICATE-----"
                />
              )}
            />
          </FormField>
        )}
        {transport !== 'udp' &&
          toggle('counted', 'Length before each message', 'Only for servers that ask for it (octet counting). Otherwise each event is a line.')}
        {toggle('with_views', 'Opened pages too', 'Who looked at which screen. That is most of the activity log.')}
        {toggle(
          'from_start',
          receiver ? 'Send the whole activity log again' : 'Send the whole activity log',
          'Otherwise it gets what happens from now on.',
        )}
        {toggle('enabled', 'Active', 'Off: events wait, and are sent when it is on again.')}
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" size="small" loading={isPending} onClick={handleSubmit(onSubmit)}>
            {receiver ? 'Save log server' : 'Add log server'}
          </Button>
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default LogReceiverFormModal;
