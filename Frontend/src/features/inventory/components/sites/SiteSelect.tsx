import { Select } from 'antd';
import { useSites } from '@/features/inventory/hooks';

const DIRECT = '';

/** Which network something is on. Null: PAMX reaches it directly. */
export function SiteSelect({
  id,
  value,
  onChange,
}: {
  id: string;
  value: string | null;
  onChange: (siteId: string | null) => void;
}) {
  const { data, isLoading } = useSites();
  return (
    <Select
      id={id}
      className="w-full"
      loading={isLoading}
      value={value ?? DIRECT}
      onChange={(next: string) => onChange(next === DIRECT ? null : next)}
      options={[
        { value: DIRECT, label: 'Reached directly' },
        ...(data ?? []).map((s) => ({ value: s.id, label: s.online ? s.name : `${s.name} (offline)` })),
      ]}
    />
  );
}

export default SiteSelect;
