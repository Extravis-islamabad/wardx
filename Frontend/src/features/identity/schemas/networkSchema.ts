import { z } from 'zod';
import type { Role } from '@/constants/enums/auth';
import { roleChoice, rolePayload } from '@/features/identity/roleChoice';
import type { NetworkPayload, RoleInfo, SignInNetwork } from '@/services/identity-services';

export const networkFormSchema = z
  .object({
    name: z.string().trim().min(2, 'At least 2 characters').max(80),
    description: z.string().max(500),
    cidrs: z.array(z.string()).min(1, 'Add an address or a range'),
    /** Role picker values: see roleChoice.ts. */
    roles: z.array(z.string()),
    users: z.array(z.string()),
  })
  .refine((v) => v.roles.length + v.users.length > 0, {
    message: 'Choose the roles or people this is for',
    path: ['roles'],
  });

export type NetworkFormValues = z.infer<typeof networkFormSchema>;

/** `known`: the roles that still exist; a deleted custom role is dropped on the next save. */
export const networkFormValues = (network: SignInNetwork | null, known: RoleInfo[] = []): NetworkFormValues => ({
  name: network?.name ?? '',
  description: network?.description ?? '',
  cidrs: network?.cidrs ?? [],
  roles: [
    ...(network?.roles ?? []),
    ...known
      .filter((r) => r.id && network?.custom_roles.includes(r.id))
      .map((r) => roleChoice({ role: 'user' as Role, custom_role_id: r.id })),
  ],
  users: network?.users.map((u) => u.id) ?? [],
});

export const networkPayload = (values: NetworkFormValues): NetworkPayload => {
  const chosen = values.roles.map(rolePayload);
  return {
    name: values.name.trim(),
    description: values.description.trim() || null,
    cidrs: values.cidrs,
    roles: chosen.flatMap((c) => ('role' in c ? [c.role] : [])),
    custom_roles: chosen.flatMap((c) => ('custom_role_id' in c ? [c.custom_role_id] : [])),
    users: values.users,
  };
};
