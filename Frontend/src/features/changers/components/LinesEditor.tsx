import { DeleteOutlined, PlusOutlined } from '@ant-design/icons';
import { Button as AntdButton, Input } from 'antd';
import { Controller, useFieldArray, type Control, type FieldErrors } from 'react-hook-form';
import { Button } from '@/components';
import { EMPTY_LINE, type ChangerFormValues, type LinesPart } from '@/features/changers/changerSchema';

interface LinesEditorProps {
  part: LinesPart;
  control: Control<ChangerFormValues>;
  errors: FieldErrors<ChangerFormValues>;
}

/** What is typed, line by line, and what has to show before and after it. */
export function LinesEditor({ part, control, errors }: LinesEditorProps) {
  const { fields, append, remove } = useFieldArray({ control, name: part });
  return (
    <div className="flex flex-col gap-2">
      {fields.map((row, i) => (
        <div key={row.id} className="grid grid-cols-1 items-center gap-2 md:grid-cols-[1fr_1.6fr_1fr_auto]">
          <Controller
            control={control}
            name={`${part}.${i}.wait`}
            render={({ field }) => (
              <Input
                {...field}
                value={i === 0 ? '' : field.value}
                disabled={i === 0}
                placeholder={i === 0 ? 'At the prompt' : 'When this shows (blank: prompt)'}
                aria-label={`Line ${i + 1}: when this shows`}
              />
            )}
          />
          <Controller
            control={control}
            name={`${part}.${i}.send`}
            render={({ field }) => (
              <Input
                {...field}
                className="font-mono"
                placeholder="Type this"
                aria-label={`Line ${i + 1}: type this`}
                status={errors[part]?.[i]?.send ? 'error' : undefined}
              />
            )}
          />
          <Controller
            control={control}
            name={`${part}.${i}.must_show`}
            render={({ field }) => (
              <Input {...field} placeholder="Answer must contain" aria-label={`Line ${i + 1}: answer must contain`} />
            )}
          />
          <AntdButton
            type="text"
            icon={<DeleteOutlined />}
            aria-label={`Remove line ${i + 1}`}
            onClick={() => remove(i)}
          />
        </div>
      ))}
      <div>
        <Button variant="admin" size="small" icon={<PlusOutlined />} onClick={() => append(EMPTY_LINE)}>
          Add line
        </Button>
      </div>
    </div>
  );
}

export default LinesEditor;
