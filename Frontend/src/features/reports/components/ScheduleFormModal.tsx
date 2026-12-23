import { zodResolver } from '@hookform/resolvers/zod';
import { Input, Modal, Select, Switch } from 'antd';
import { useEffect } from 'react';
import { Controller, useForm } from 'react-hook-form';
import { Box, Button, FormField, ModalFooter, ModalTitle } from '@/components';
import { useReaders, useSaveSchedule } from '@/features/reports/hooks';
import {
  FREQUENCIES,
  HOURS,
  MONTH_DAYS,
  REPORT_KINDS,
  WEEKDAYS,
  scheduleFormSchema,
  scheduleFormValues,
  schedulePayload,
  type ScheduleFormValues,
} from '@/features/reports/schemas/reportSchemas';
import type { Schedule } from '@/services/reports-services';
import { notify } from '@/utils/notify';

interface ScheduleFormModalProps {
  open: boolean;
  schedule: Schedule | null;
  onClose: () => void;
}

export function ScheduleFormModal({ open, schedule, onClose }: ScheduleFormModalProps) {
  const { mutateAsync: save, isPending } = useSaveSchedule();
  const readers = useReaders(open);
  const {
    control,
    handleSubmit,
    reset,
    watch,
    formState: { errors },
  } = useForm<ScheduleFormValues>({
    resolver: zodResolver(scheduleFormSchema),
    defaultValues: scheduleFormValues(null),
  });
  const kind = watch('kind');
  const frequency = watch('frequency');
  const zone = watch('time_zone');

  useEffect(() => {
    if (open) reset(scheduleFormValues(schedule));
  }, [open, schedule, reset]);

  const onSubmit = async (values: ScheduleFormValues) => {
    try {
      await save({ id: schedule?.id ?? null, payload: schedulePayload(values) });
      notify.success(schedule ? 'Schedule saved' : 'Schedule added');
      onClose();
    } catch {
      // apiClient's interceptor already toasted the failure.
    }
  };

  const select = (name: 'kind' | 'frequency' | 'hour' | 'weekday' | 'month_day', options: { value: string | number; label: string }[]) => (
    <Controller
      control={control}
      name={name}
      render={({ field }) => <Select {...field} id={`report-${name}`} className="w-full" options={options} />}
    />
  );

  return (
    <Modal
      open={open}
      width={600}
      title={<ModalTitle>{schedule ? `Edit ${schedule.name}` : 'New schedule'}</ModalTitle>}
      onCancel={onClose}
      footer={null}
      destroyOnHidden
    >
      <Box className="border-0 px-2">
        <FormField label="Name" htmlFor="report-name" required error={errors.name?.message}>
          <Controller
            control={control}
            name="name"
            render={({ field }) => (
              <Input
                {...field}
                id="report-name"
                placeholder="Weekly password use"
                status={errors.name ? 'error' : undefined}
              />
            )}
          />
        </FormField>
        <FormField label="Report" htmlFor="report-kind" hint={REPORT_KINDS.find((k) => k.value === kind)?.hint}>
          {select('kind', REPORT_KINDS)}
        </FormField>
        <div className="grid grid-cols-1 gap-x-3 sm:grid-cols-3">
          <FormField label="Repeat" htmlFor="report-frequency">
            {select('frequency', FREQUENCIES)}
          </FormField>
          {frequency === 'weekly' && (
            <FormField label="On" htmlFor="report-weekday">
              {select('weekday', WEEKDAYS)}
            </FormField>
          )}
          {frequency === 'monthly' && (
            <FormField label="On" htmlFor="report-month_day">
              {select('month_day', MONTH_DAYS)}
            </FormField>
          )}
          <FormField label="At" htmlFor="report-hour" hint={zone}>
            {select('hour', HOURS)}
          </FormField>
        </div>
        <FormField
          label="Tell these people"
          htmlFor="report-recipients"
          hint="They get a notification in PAMX. Only people who may see the audit trail can open reports."
        >
          <Controller
            control={control}
            name="recipients"
            render={({ field }) => (
              <Select
                {...field}
                id="report-recipients"
                mode="multiple"
                className="w-full"
                loading={readers.isFetching}
                placeholder="Nobody"
                options={readers.data?.map((r) => ({ value: r.id, label: r.name }))}
                showSearch={{ optionFilterProp: 'label' }}
              />
            )}
          />
        </FormField>
        <FormField label="Active" htmlFor="report-enabled">
          <Controller
            control={control}
            name="enabled"
            render={({ field }) => <Switch id="report-enabled" checked={field.value} onChange={field.onChange} />}
          />
        </FormField>
        <ModalFooter>
          <Button variant="admin" size="small" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" size="small" loading={isPending} onClick={handleSubmit(onSubmit)}>
            {schedule ? 'Save schedule' : 'Add schedule'}
          </Button>
        </ModalFooter>
      </Box>
    </Modal>
  );
}

export default ScheduleFormModal;
