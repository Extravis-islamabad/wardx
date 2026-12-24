import { z } from 'zod';
import type { TicketSystem, TicketSystemPayload } from '@/services/ticket-systems-services';

export const KIND_LABEL = { servicenow: 'ServiceNow', remedy: 'BMC Remedy / Helix' } as const;
export const KIND_OPTIONS = [
  { value: 'servicenow', label: KIND_LABEL.servicenow },
  { value: 'remedy', label: KIND_LABEL.remedy },
];

const nameInRemedy = z
  .string()
  .trim()
  .min(1, 'Needed')
  .max(120)
  .regex(/^[^'"(),\\]+$/, 'No quotes, brackets or commas');

const formSchema = z.object({
  prefix: z
    .string()
    .trim()
    .regex(/^[A-Za-z0-9_-]{1,20}$/, 'Letters and digits'),
  form: nameInRemedy,
  number_field: nameInRemedy,
  status_field: nameInRemedy,
  assignee_field: z.union([z.literal(''), nameInRemedy]),
  closed: z.array(z.string().max(80)).max(30),
  log_form: nameInRemedy,
});

export const ticketSystemFormSchema = z
  .object({
    name: z.string().trim().min(2, 'At least 2 characters').max(120),
    kind: z.enum(['servicenow', 'remedy']),
    url: z
      .string()
      .trim()
      .max(500)
      .regex(/^https:\/\/\S+$/, 'Give an address that starts with https://'),
    username: z.string().trim().min(1, 'Give the user PAMX signs in as').max(255),
    /** Empty while the saved one stays. */
    password: z.string().max(1000),
    password_needed: z.boolean(),
    ca_pem: z.string().max(50_000),
    enabled: z.boolean(),
    assigned_only: z.boolean(),
    write_notes: z.boolean(),
    own_forms: z.boolean(),
    forms: z.array(formSchema).max(20),
  })
  .refine((v) => !v.password_needed || !!v.password, { message: 'Give the password', path: ['password'] });
export type TicketSystemFormValues = z.infer<typeof ticketSystemFormSchema>;

export const ticketSystemFormValues = (s: TicketSystem | null): TicketSystemFormValues => ({
  name: s?.name ?? '',
  kind: s?.kind ?? 'servicenow',
  url: s?.url ?? '',
  username: s?.username ?? '',
  password: '',
  password_needed: !s,
  ca_pem: s?.ca_pem ?? '',
  enabled: s?.enabled ?? true,
  assigned_only: s?.assigned_only ?? false,
  write_notes: s?.write_notes ?? true,
  own_forms: !!s?.forms.length,
  forms: (s?.forms ?? []).map((f) => ({ ...f, assignee_field: f.assignee_field ?? '' })),
});

export const ticketSystemPayload = (v: TicketSystemFormValues): TicketSystemPayload => ({
  name: v.name,
  kind: v.kind,
  url: v.url,
  username: v.username,
  password: v.password || null,
  ca_pem: v.ca_pem.trim() || null,
  enabled: v.enabled,
  assigned_only: v.assigned_only,
  write_notes: v.write_notes,
  forms:
    v.kind === 'remedy' && v.own_forms ? v.forms.map((f) => ({ ...f, assignee_field: f.assignee_field || null })) : [],
});
