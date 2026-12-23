import { z } from 'zod';
import { Role } from '@/constants/enums/auth';

export const strongPassword = z
  .string()
  .min(12, 'At least 12 characters')
  .refine(
    (v) => [/[a-z]/, /[A-Z]/, /\d/, /[^A-Za-z0-9]/].filter((r) => r.test(v)).length >= 3,
    'Mix at least three of: lower case, upper case, digits, symbols',
  );

export const userNameField = z
  .string()
  .trim()
  .min(3, 'At least 3 characters')
  .max(150)
  .regex(/^[A-Za-z0-9._@-]+$/, 'Letters, digits and . _ @ - only');

export const userFormSchema = z.object({
  username: userNameField,
  full_name: z.string().max(255).optional(),
  email: z.union([z.literal(''), z.email()]).optional(),
  /** A `roleChoice` value: built-in or custom. */
  role: z.string().min(1),
  password: strongPassword,
});

export type UserFormValues = z.infer<typeof userFormSchema>;

export const userFormDefaults: UserFormValues = {
  username: '',
  full_name: '',
  email: '',
  role: Role.USER,
  password: '',
};
