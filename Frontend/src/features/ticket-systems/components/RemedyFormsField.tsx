import { DeleteOutlined, PlusOutlined } from '@ant-design/icons';
import { Input, Select } from 'antd';
import { Controller, useFieldArray, type Control, type FieldErrors } from 'react-hook-form';
import { Button, FormField } from '@/components';
import type { TicketSystemFormValues } from '@/features/ticket-systems/schemas/ticketSystemSchemas';

const TEXTS = [
  ['prefix', 'Numbers start with'],
  ['form', 'Form'],
  ['number_field', 'Number field'],
  ['status_field', 'Status field'],
  ['assignee_field', 'Assignee login field'],
  ['log_form', 'Work log form'],
] as const;

const EMPTY = {
  prefix: '',
  form: '',
  number_field: '',
  status_field: 'Status',
  assignee_field: '',
  closed: ['Closed'],
  log_form: '',
};

interface RemedyFormsFieldProps {
  control: Control<TicketSystemFormValues>;
  errors: FieldErrors<TicketSystemFormValues>;
}

/** Which Remedy form holds which tickets, for sites that renamed them. */
export function RemedyFormsField({ control, errors }: RemedyFormsFieldProps) {
  const { fields, append, remove } = useFieldArray({ control, name: 'forms' });
  return (
    <div className="mb-3 space-y-3">
      {fields.map((row, i) => (
        <div key={row.id} className="rounded-md border border-(--border) p-3">
          <div className="grid grid-cols-1 gap-x-3 sm:grid-cols-2">
            {TEXTS.map(([name, label]) => (
              <FormField
                key={name}
                label={label}
                htmlFor={`form-${i}-${name}`}
                error={errors.forms?.[i]?.[name]?.message}
              >
                <Controller
                  control={control}
                  name={`forms.${i}.${name}`}
                  render={({ field }) => <Input {...field} id={`form-${i}-${name}`} size="small" />}
                />
              </FormField>
            ))}
          </div>
          <FormField label="Statuses that count as closed" htmlFor={`form-${i}-closed`}>
            <Controller
              control={control}
              name={`forms.${i}.closed`}
              render={({ field }) => (
                <Select {...field} id={`form-${i}-closed`} mode="tags" className="w-full" size="small" open={false} />
              )}
            />
          </FormField>
          <Button variant="admin" size="small" icon={<DeleteOutlined />} onClick={() => remove(i)}>
            Remove form
          </Button>
        </div>
      ))}
      <Button variant="admin" size="small" icon={<PlusOutlined />} onClick={() => append(EMPTY)}>
        Add form
      </Button>
    </div>
  );
}

export default RemedyFormsField;
