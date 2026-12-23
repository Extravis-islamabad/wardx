import { z } from 'zod';

export const loginFormSchema = z.object({
  /** Only asked for when several companies share this installation; empty for the main one. */
  company: z.string().trim().max(40),
  username: z.string().min(1, 'Enter your username'),
  password: z.string().min(1, 'Enter your password'),
});

export type LoginFormValues = z.infer<typeof loginFormSchema>;

export const loginFormDefaults: LoginFormValues = { company: '', username: '', password: '' };
