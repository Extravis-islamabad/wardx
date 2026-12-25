import { z } from 'zod';

const MIN_LENGTH = 12;

export const lockPasswordSchema = z
  .object({
    changing: z.boolean(),
    current: z.string(),
    new: z.string().min(MIN_LENGTH, `At least ${MIN_LENGTH} characters`).max(255),
    again: z.string(),
  })
  .refine((v) => !v.changing || v.current, { path: ['current'], message: 'Type your lock password so far' })
  .refine((v) => v.new === v.again, { path: ['again'], message: 'The two are not the same' });

export type LockPasswordValues = z.infer<typeof lockPasswordSchema>;

export const newLockSchema = z.object({
  name: z.string().trim().min(1, 'Give it a name').max(100),
  description: z.string().max(1000),
  password: z.string().min(1, 'Type your lock password'),
});

export type NewLockValues = z.infer<typeof newLockSchema>;
export const newLockDefaults: NewLockValues = { name: '', description: '', password: '' };
