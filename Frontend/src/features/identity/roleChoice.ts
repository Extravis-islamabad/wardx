import type { Role } from '@/constants/enums/auth';
import type { RoleInfo } from '@/services/identity-services';

/**
 * One picker covers built-in and custom roles, so its value says which kind it is:
 * a built-in role's key, or `custom:` and the custom role's id.
 */
const CUSTOM = 'custom:';

export const roleChoice = (r: { role: Role; custom_role_id?: string | null }): string =>
  r.custom_role_id ? `${CUSTOM}${r.custom_role_id}` : r.role;

export const rolePayload = (choice: string): { role: Role } | { custom_role_id: string } =>
  choice.startsWith(CUSTOM) ? { custom_role_id: choice.slice(CUSTOM.length) } : { role: choice as Role };

/** Grouped options for a Select. */
export const roleChoiceOptions = (roles: RoleInfo[] | undefined) => {
  const option = (r: RoleInfo) => ({ value: r.key ?? `${CUSTOM}${r.id}`, label: r.name });
  const custom = roles?.filter((r) => r.id) ?? [];
  return [
    { label: 'Built-in', options: roles?.filter((r) => r.key).map(option) ?? [] },
    ...(custom.length ? [{ label: 'Custom', options: custom.map(option) }] : []),
  ];
};
