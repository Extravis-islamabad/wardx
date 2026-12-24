import { Input, Select } from 'antd';
import { FormField } from '@/components';
import type { TemplateField } from '@/services/inventory-services';

export type FieldValues = Record<string, string>;

interface TemplateFieldInputsProps {
  fields: TemplateField[];
  value: FieldValues;
  onChange: (value: FieldValues) => void;
  /** Secret fields that already hold a value: left blank, they keep it. */
  filled?: string[];
}

/** One input per template field. */
export function TemplateFieldInputs({ fields, value, onChange, filled = [] }: TemplateFieldInputsProps) {
  return (
    <>
      {fields.map((f) => {
        const id = `field-${f.key}`;
        const kept = f.secret && filled.includes(f.key);
        const set = (v: string | undefined) => onChange({ ...value, [f.key]: v ?? '' });
        const common = {
          id,
          value: value[f.key] ?? '',
          placeholder: kept ? 'Stored. Leave blank to keep it.' : undefined,
          autoComplete: f.secret ? 'new-password' : 'off',
          onChange: (e: { target: { value: string } }) => set(e.target.value),
        };
        return (
          <FormField
            key={f.key}
            label={f.label}
            htmlFor={id}
            required={f.required}
            hint={f.help ?? (f.secret ? 'Encrypted; shown only to who has access at the time' : undefined)}
          >
            {f.kind === 'choice' ? (
              <Select
                id={id}
                className="w-full"
                allowClear={!f.required}
                value={value[f.key] || undefined}
                onChange={set}
                options={f.options.map((o) => ({ value: o, label: o }))}
              />
            ) : f.kind === 'notes' ? (
              <Input.TextArea {...common} rows={3} />
            ) : f.secret ? (
              <Input.Password {...common} />
            ) : (
              <Input
                {...common}
                type={f.kind === 'url' ? 'url' : 'text'}
                inputMode={f.kind === 'number' ? 'decimal' : undefined}
              />
            )}
          </FormField>
        );
      })}
    </>
  );
}

/** Labels of required fields still empty. */
export const missingFields = (fields: TemplateField[], value: FieldValues, filled: string[] = []): string[] =>
  fields.filter((f) => f.required && !value[f.key]?.trim() && !filled.includes(f.key)).map((f) => f.label);

export default TemplateFieldInputs;
