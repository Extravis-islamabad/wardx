import { z } from 'zod';
import { strongPassword, userNameField } from '@/features/identity/schemas/userSchema';

export const companyFormSchema = z.object({
  name: z.string().trim().min(2, 'At least 2 characters').max(120),
  code: z
    .string()
    .trim()
    .toLowerCase()
    .min(2, 'At least 2 characters')
    .max(40)
    .regex(/^[a-z0-9]([a-z0-9-]*[a-z0-9])$/, 'Small letters, digits and - only'),
  admin_username: userNameField,
  admin_password: strongPassword,
});

export type CompanyFormValues = z.infer<typeof companyFormSchema>;

export const companyFormDefaults: CompanyFormValues = {
  name: '',
  code: '',
  admin_username: 'admin',
  admin_password: '',
};
