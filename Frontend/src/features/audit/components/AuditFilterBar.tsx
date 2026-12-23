import { Checkbox, DatePicker, Input, Select } from 'antd';
import type { Dayjs } from 'dayjs';
import type { AuditFilters } from '@/services/audit-services';

interface AuditFilterBarProps {
  value: AuditFilters;
  onChange: (value: AuditFilters) => void;
}

/** Who, what, when and how it went. */
export function AuditFilterBar({ value, onChange }: AuditFilterBarProps) {
  const setRange = (range: [Dayjs | null, Dayjs | null] | null) =>
    onChange({
      ...value,
      since: range?.[0]?.startOf('day').toISOString(),
      until: range?.[1]?.add(1, 'day').startOf('day').toISOString(),
    });
  return (
    <div className="flex flex-wrap items-center gap-3">
      <Input.Search
        allowClear
        className="max-w-72"
        aria-label="Search the trail"
        placeholder="Person, action or address"
        onSearch={(v) => onChange({ ...value, search: v.trim() || undefined })}
      />
      <DatePicker.RangePicker allowEmpty={[true, true]} onChange={setRange} />
      <Select
        className="w-36"
        aria-label="Outcome"
        value={value.outcome ?? ''}
        options={[
          { value: '', label: 'Any outcome' },
          { value: 'success', label: 'Succeeded' },
          { value: 'failure', label: 'Failed' },
        ]}
        onChange={(v: string) => onChange({ ...value, outcome: v || undefined })}
      />
      <Checkbox
        checked={!value.hide_views}
        onChange={(e) => onChange({ ...value, hide_views: e.target.checked ? undefined : true })}
      >
        Include page views
      </Checkbox>
    </div>
  );
}

export default AuditFilterBar;
