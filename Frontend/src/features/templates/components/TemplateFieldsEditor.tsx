import { ArrowDownOutlined, ArrowUpOutlined, DeleteOutlined, PlusOutlined } from '@ant-design/icons';
import { Button as AntdButton, Checkbox, Input, Select, Tooltip } from 'antd';
import { Controller, useFieldArray, useWatch, type Control, type FieldErrors, type UseFormSetValue } from 'react-hook-form';
import { Button, Text } from '@/components';
import { canBeSecret, FIELD_KINDS } from '@/features/templates/fieldKinds';
import { newField, type TemplateFormValues } from '@/features/templates/templateSchema';

interface TemplateFieldsEditorProps {
  control: Control<TemplateFormValues>;
  errors: FieldErrors<TemplateFormValues>;
  setValue: UseFormSetValue<TemplateFormValues>;
}

/** The ordered fields of a template, one row each. */
export function TemplateFieldsEditor({ control, errors, setValue }: TemplateFieldsEditorProps) {
  // `rowId`, as a field has a key of its own.
  const { fields, append, remove, move } = useFieldArray({ control, name: 'fields', keyName: 'rowId' });
  const values = useWatch({ control, name: 'fields' });

  return (
    <div className="flex flex-col gap-2">
      {fields.map((row, i) => {
        const kind = values?.[i]?.kind ?? row.kind;
        const error = errors.fields?.[i];
        const name = values?.[i]?.label || `field ${i + 1}`;
        return (
          <div key={row.rowId} className="rounded border border-(--border) p-2.5">
            <div className="flex flex-wrap items-center gap-2">
              <Controller
                control={control}
                name={`fields.${i}.label`}
                render={({ field }) => (
                  <Input
                    {...field}
                    className="!w-auto min-w-40 flex-1"
                    placeholder="Field name"
                    aria-label={`Name of field ${i + 1}`}
                    status={error?.label ? 'error' : undefined}
                  />
                )}
              />
              <Controller
                control={control}
                name={`fields.${i}.kind`}
                render={({ field }) => (
                  <Select
                    {...field}
                    className="w-36"
                    aria-label={`Kind of ${name}`}
                    options={FIELD_KINDS}
                    onChange={(v) => {
                      field.onChange(v);
                      if (!canBeSecret(v)) setValue(`fields.${i}.secret`, false);
                    }}
                  />
                )}
              />
              <Controller
                control={control}
                name={`fields.${i}.secret`}
                render={({ field }) => (
                  <Tooltip title="Encrypted; shown only with the password, on a check-out">
                    <Checkbox
                      checked={field.value}
                      disabled={!canBeSecret(kind)}
                      onChange={(e) => field.onChange(e.target.checked)}
                    >
                      Secret
                    </Checkbox>
                  </Tooltip>
                )}
              />
              <Controller
                control={control}
                name={`fields.${i}.required`}
                render={({ field }) => (
                  <Checkbox checked={field.value} onChange={(e) => field.onChange(e.target.checked)}>
                    Required
                  </Checkbox>
                )}
              />
              <span className="ml-auto flex">
                <AntdButton
                  type="text"
                  size="small"
                  aria-label={`Move ${name} up`}
                  icon={<ArrowUpOutlined />}
                  disabled={i === 0}
                  onClick={() => move(i, i - 1)}
                />
                <AntdButton
                  type="text"
                  size="small"
                  aria-label={`Move ${name} down`}
                  icon={<ArrowDownOutlined />}
                  disabled={i === fields.length - 1}
                  onClick={() => move(i, i + 1)}
                />
                <AntdButton
                  type="text"
                  size="small"
                  aria-label={`Remove ${name}`}
                  icon={<DeleteOutlined />}
                  onClick={() => remove(i)}
                />
              </span>
            </div>
            {kind === 'choice' && (
              <Controller
                control={control}
                name={`fields.${i}.options`}
                render={({ field }) => (
                  <Select
                    {...field}
                    mode="tags"
                    className="!mt-2 w-full"
                    aria-label={`Choices of ${name}`}
                    placeholder="Type a choice and press Enter"
                    tokenSeparators={[',']}
                    open={false}
                    suffixIcon={null}
                    status={error?.options ? 'error' : undefined}
                  />
                )}
              />
            )}
            <Controller
              control={control}
              name={`fields.${i}.help`}
              render={({ field }) => (
                <Input
                  {...field}
                  className="!mt-2"
                  size="small"
                  variant="filled"
                  placeholder="Hint under the field (optional)"
                  aria-label={`Hint for ${name}`}
                />
              )}
            />
            {(error?.label?.message ?? error?.options?.message) && (
              <Text variant="caption" className="mt-1 text-(--error)">
                {error?.label?.message ?? error?.options?.message}
              </Text>
            )}
          </div>
        );
      })}
      <div>
        <Button variant="admin" size="small" icon={<PlusOutlined />} onClick={() => append(newField)}>
          Add field
        </Button>
      </div>
    </div>
  );
}

export default TemplateFieldsEditor;
