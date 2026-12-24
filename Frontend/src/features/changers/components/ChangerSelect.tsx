import { Select } from 'antd';
import { useChangers } from '@/features/changers/hooks';

interface ChangerSelectProps {
  id: string;
  value: string | null;
  onChange: (changerId: string | null) => void;
}

/** The written password changer a target uses. Null: its passwords are only stored. */
export function ChangerSelect({ id, value, onChange }: ChangerSelectProps) {
  const { data, isLoading } = useChangers();
  return (
    <Select
      id={id}
      className="w-full"
      loading={isLoading}
      allowClear
      showSearch
      optionFilterProp="label"
      placeholder="None: passwords are stored, not changed"
      value={value ?? undefined}
      onChange={(next?: string) => onChange(next ?? null)}
      options={data?.map((c) => ({ value: c.id, label: c.name }))}
    />
  );
}

export default ChangerSelect;
