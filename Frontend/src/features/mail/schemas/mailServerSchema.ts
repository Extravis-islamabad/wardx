import { z } from 'zod';
import type { MailServer, MailServerPayload } from '@/services/mail-services';

export const MAIL_SECURITY = [
  { value: 'starttls', label: 'STARTTLS' },
  { value: 'tls', label: 'TLS' },
  { value: 'none', label: 'None' },
];
export const MAIL_PORT = { starttls: 587, tls: 465, none: 25 } as const;

export const mailServerSchema = z.object({
  enabled: z.boolean(),
  host: z
    .string()
    .trim()
    .regex(/^[A-Za-z0-9._:-]+$/, 'A host name or an IP address')
    .max(253),
  port: z.number().int().min(1).max(65535),
  security: z.enum(['starttls', 'tls', 'none']),
  ca_pem: z.string().max(50_000),
  username: z.string().trim().max(255),
  password: z.string().max(500),
  from_address: z.string().trim().email('An e-mail address').max(255),
  from_name: z.string().trim().max(80),
  console_url: z
    .string()
    .trim()
    .regex(/^https?:\/\/\S+$/, 'Starts with https://')
    .max(500),
  brief: z.boolean(),
});
export type MailServerValues = z.infer<typeof mailServerSchema>;

export const mailServerValues = (s: MailServer | null): MailServerValues => ({
  enabled: s?.enabled ?? true,
  host: s?.host ?? '',
  port: s?.port ?? MAIL_PORT.starttls,
  security: s?.security ?? 'starttls',
  ca_pem: s?.ca_pem ?? '',
  username: s?.username ?? '',
  password: '',
  from_address: s?.from_address ?? '',
  from_name: s?.from_name ?? 'PAMX',
  // Whoever sets this up is looking at the right address.
  console_url: s?.console_url ?? window.location.origin,
  brief: s?.brief ?? false,
});

export const mailServerPayload = (v: MailServerValues): MailServerPayload => ({
  ...v,
  username: v.security === 'none' ? '' : v.username,
  password: v.security === 'none' || !v.username ? null : v.password || null,
  ca_pem: v.security === 'none' ? null : v.ca_pem.trim() || null,
});
