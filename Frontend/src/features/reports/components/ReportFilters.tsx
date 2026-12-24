import { DeleteOutlined, PlusOutlined } from '@ant-design/icons';
import { Input, InputNumber, Select } from 'antd';
import { Button } from '@/components';
import { OPERATORS, needsValue, newFilter } from '@/features/reports/schemas/customReports';
import type { FilterValue, ReportColumn, ReportFilter } from '@/services/reports-services';

interface ValueProps {
  column: ReportColumn;
  value: FilterValue;
  label: string;
  onChange: (value: FilterValue) => void;
}

function FilterValueInput({ column, value, label, onChange }: ValueProps) {
  if (column.type === 'yes_no')
    return (
      <Select
        aria-label={label}
        className="w-full"
        value={value === true}
        onChange={onChange}
        options={[
          { value: true, label: 'Yes' },
          { value: false, label: 'No' },
        ]}
      />
    );
  if (column.type === 'number' || column.type === 'time')
    return (
      <InputNumber
        aria-label={label}
        className="!w-full"
        min={0}
        precision={0}
        value={typeof value === 'number' ? value : null}
        onChange={onChange}
        suffix={column.type === 'time' ? 'days' : undefined}
      />
    );
  if (column.type === 'list')
    return (
      <Input
        aria-label={label}
        value={typeof value === 'string' ? value : ''}
        onChange={(e) => onChange(e.target.value)}
      />
    );
  return (
    <Select
      aria-label={label}
      mode="tags"
      className="w-full"
      placeholder="One or more"
      value={Array.isArray(value) ? value : []}
      onChange={onChange}
      options={column.choices.map((c) => ({ value: c, label: c }))}
      open={column.choices.length ? undefined : false}
      suffixIcon={null}
    />
  );
}

interface ReportFiltersProps {
  columns: ReportColumn[];
  filters: ReportFilter[];
  onChange: (filters: ReportFilter[]) => void;
}

/** The conditions of a report; a row has to meet all of them. */
export function ReportFilters({ columns, filters, onChange }: ReportFiltersProps) {
  const change = (at: number, next: Partial<ReportFilter>) =>
    onChange(filters.map((f, i) => (i === at ? { ...f, ...next } : f)));
  const options = columns.map((c) => ({ value: c.key, label: c.label }));

  return (
    <div className="space-y-2">
      {filters.map((f, i) => {
        const column = columns.find((c) => c.key === f.column);
        if (!column) return null;
        return (
          <div key={`${i}-${f.column}`} className="rounded-md border border-(--border) p-2">
            <div className="flex items-center gap-2">
              <Select
                aria-label={`Condition ${i + 1}: column`}
                className="min-w-0 flex-1"
                value={f.column}
                options={options}
                showSearch={{ optionFilterProp: 'label' }}
                onChange={(key) => {
                  const next = columns.find((c) => c.key === key);
                  if (next) change(i, newFilter(key, next.type));
                }}
              />
              <Button
                variant="admin"
                size="small"
                icon={<DeleteOutlined />}
                aria-label={`Remove condition ${i + 1}`}
                onClick={() => onChange(filters.filter((_, at) => at !== i))}
              />
            </div>
            <div className="mt-2 grid grid-cols-2 gap-2">
              <Select
                aria-label={`Condition ${i + 1}: how`}
                value={f.op}
                options={OPERATORS[column.type]}
                onChange={(op) =>
                  change(i, {
                    op,
                    value: !needsValue(op) ? null : f.value === null ? newFilter(column.key, column.type).value : f.value,
                  })
                }
              />
              {needsValue(f.op) && (
                <FilterValueInput
                  column={column}
                  value={f.value}
                  label={`Condition ${i + 1}: value`}
                  onChange={(value) => change(i, { value })}
                />
              )}
            </div>
          </div>
        );
      })}
      <Button
        variant="admin"
        size="small"
        icon={<PlusOutlined />}
        disabled={!columns.length || filters.length >= 20}
        onClick={() => columns[0] && onChange([...filters, newFilter(columns[0].key, columns[0].type)])}
      >
        Add condition
      </Button>
    </div>
  );
}

export default ReportFilters;
