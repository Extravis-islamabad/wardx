import { Checkbox, Skeleton } from 'antd';
import { useMemo } from 'react';
import { usePermissionCatalog } from '@/features/identity/hooks';
import type { PermissionInfo } from '@/services/identity-services';

interface PermissionPickerProps {
  value: string[];
  onChange?: (value: string[]) => void;
}

const byModule = (catalog: PermissionInfo[]): [string, PermissionInfo[]][] => {
  const groups = new Map<string, PermissionInfo[]>();
  for (const p of catalog) groups.set(p.module, [...(groups.get(p.module) ?? []), p]);
  return [...groups];
};

/**
 * Permissions by console module. Ticking one ticks what it needs; clearing one clears
 * what depends on it, so the choice always works as shown.
 */
export function PermissionPicker({ value, onChange }: PermissionPickerProps) {
  const catalog = usePermissionCatalog();
  const all = useMemo(() => catalog.data ?? [], [catalog.data]);
  const groups = useMemo(() => byModule(all), [all]);
  const held = new Set(value);

  const set = (names: string[], on: boolean) => {
    const next = new Set(value);
    const todo = [...names];
    while (todo.length) {
      const name = todo.pop() as string;
      if (on) {
        next.add(name);
        todo.push(...(all.find((p) => p.codename === name)?.requires.filter((r) => !next.has(r)) ?? []));
      } else {
        next.delete(name);
        todo.push(...all.filter((p) => p.requires.includes(name) && next.has(p.codename)).map((p) => p.codename));
      }
    }
    onChange?.([...next]);
  };

  if (catalog.isLoading) return <Skeleton active />;
  return (
    <div className="grid grid-cols-1 gap-x-8 gap-y-4 md:grid-cols-2">
      {groups.map(([module, items]) => {
        const names = items.map((p) => p.codename);
        const on = names.filter((n) => held.has(n)).length;
        return (
          <fieldset key={module} className="m-0 min-w-0 border-0 p-0">
            <legend className="mb-1.5 w-full border-b border-(--border) p-0 pb-1.5">
              <Checkbox
                disabled={!onChange}
                checked={on === names.length}
                indeterminate={on > 0 && on < names.length}
                onChange={(e) => set(names, e.target.checked)}
              >
                <span className="font-semibold">{module}</span>
              </Checkbox>
            </legend>
            {items.map((p) => (
              <Checkbox
                key={p.codename}
                className="flex! items-start! py-1!"
                disabled={!onChange}
                checked={held.has(p.codename)}
                onChange={(e) => set([p.codename], e.target.checked)}
              >
                <span className="block text-[13px]">{p.label}</span>
                <span className="block text-xs text-(--muted-foreground)">{p.description}</span>
              </Checkbox>
            ))}
          </fieldset>
        );
      })}
    </div>
  );
}

export default PermissionPicker;
