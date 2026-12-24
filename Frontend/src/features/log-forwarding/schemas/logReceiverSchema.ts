import { z } from 'zod';
import type { LogReceiver, LogReceiverPayload } from '@/services/log-receivers-services';

export const LOG_TRANSPORTS = [
  { value: 'tls', label: 'TLS' },
  { value: 'tcp', label: 'TCP' },
  { value: 'udp', label: 'UDP' },
];
export const LOG_FORMATS = [
  { value: 'cef', label: 'CEF' },
  { value: 'leef', label: 'LEEF' },
  { value: 'json', label: 'JSON' },
];
export const USUAL_PORT = { tls: 6514, tcp: 514, udp: 514 } as const;

export const logReceiverSchema = z.object({
  name: z.string().trim().min(2, 'At least 2 characters').max(80),
  enabled: z.boolean(),
  host: z
    .string()
    .trim()
    .regex(/^[A-Za-z0-9._:-]+$/, 'A host name or an IP address')
    .max(253),
  port: z.number().int().min(1).max(65535),
  transport: z.enum(['tls', 'tcp', 'udp']),
  format: z.enum(['cef', 'leef', 'json']),
  counted: z.boolean(),
  ca_pem: z.string().max(50_000),
  with_views: z.boolean(),
  from_start: z.boolean(),
});
export type LogReceiverValues = z.infer<typeof logReceiverSchema>;

export const logReceiverValues = (r: LogReceiver | null): LogReceiverValues => ({
  name: r?.name ?? '',
  enabled: r?.enabled ?? true,
  host: r?.host ?? '',
  port: r?.port ?? USUAL_PORT.tls,
  transport: r?.transport ?? 'tls',
  format: r?.format ?? 'cef',
  counted: r?.counted ?? false,
  ca_pem: r?.ca_pem ?? '',
  with_views: r?.with_views ?? false,
  from_start: false,
});

export const logReceiverPayload = (v: LogReceiverValues): LogReceiverPayload => ({
  ...v,
  counted: v.transport !== 'udp' && v.counted,
  ca_pem: v.ca_pem.trim() || null,
});
