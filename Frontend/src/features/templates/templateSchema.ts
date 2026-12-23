import { z } from 'zod';
import { DEFAULT_SECRET_TYPE } from '@/constants/enums/inventory';
import type { SecretTemplate, TemplatePayload } from '@/services/inventory-services';

const fieldSchema = z
  .object({
    /** Set on a field the template already has. */
    key: z.string().optional(),
    label: z.string().trim().min(1, 'Name it').max(60),
    kind: z.enum(['text', 'notes', 'url', 'number', 'choice']),
    secret: z.boolean(),
    required: z.boolean(),
    help: z.string().max(200),
    options: z.array(z.string()),
  })
  .refine((f) => f.kind !== 'choice' || f.options.length > 0, { path: ['options'], message: 'Add the choices' });

export const templateFormSchema = z.object({
  name: z.string().trim().min(2, 'At least 2 characters').max(80),
  description: z.string().max(500),
  secret_type: z.string(),
  fields: z.array(fieldSchema).max(30, 'At most 30 fields'),
});

export type TemplateFormValues = z.infer<typeof templateFormSchema>;

export const newField: TemplateFormValues['fields'][number] = {
  label: '',
  kind: 'text',
  secret: false,
  required: false,
  help: '',
  options: [],
};

export const templateFormValues = (t: SecretTemplate | null): TemplateFormValues =>
  t
    ? {
        name: t.name,
        description: t.description ?? '',
        secret_type: t.secret_type,
        fields: t.fields.map((f) => ({ ...f, help: f.help ?? '' })),
      }
    : { name: '', description: '', secret_type: DEFAULT_SECRET_TYPE, fields: [newField] };

export const templatePayload = (v: TemplateFormValues): TemplatePayload => ({
  ...v,
  description: v.description || null,
  fields: v.fields.map((f) => ({
    ...f,
    help: f.help || null,
    options: f.kind === 'choice' ? f.options : [],
  })),
});
