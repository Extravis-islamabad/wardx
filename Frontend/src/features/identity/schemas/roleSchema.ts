import { z } from 'zod';

export const roleFormSchema = z.object({
  name: z.string().trim().min(2, 'At least 2 characters').max(60),
  description: z.string().max(500).optional(),
  permissions: z.array(z.string()).min(1, 'Choose at least one permission'),
  requires_mfa: z.boolean(),
});

export type RoleFormValues = z.infer<typeof roleFormSchema>;

export const roleFormDefaults: RoleFormValues = { name: '', description: '', permissions: [], requires_mfa: false };
