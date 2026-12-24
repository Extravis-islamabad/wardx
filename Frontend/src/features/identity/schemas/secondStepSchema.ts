import { z } from 'zod';
import type { SecondStep, SecondStepPayload } from '@/services/identity-services';

export const SECOND_STEP_KINDS = [
  { value: 'radius', label: 'RADIUS' },
  { value: 'duo', label: 'Duo' },
];

const lines = (text: string) =>
  text
    .split(/[\n,]+/)
    .map((s) => s.trim())
    .filter(Boolean);

export const secondStepSchema = z
  .object({
    kind: z.enum(['radius', 'duo']),
    name: z.string().trim().min(2, 'At least 2 characters').max(60),
    enabled: z.boolean(),
    roles: z.array(z.string()),
    send_name: z.enum(['username', 'email']),
    /** One a line. */
    servers: z.string(),
    push_word: z.string().trim().max(60),
    timeout_seconds: z.number().int().min(3).max(60),
    api_host: z.string().trim().max(253),
    client_id: z.string().trim().max(60),
    /** Empty while the saved one stays. */
    secret: z.string().max(200),
    secret_needed: z.boolean(),
  })
  .superRefine((v, ctx) => {
    const need = (path: string, message: string) => ctx.addIssue({ code: 'custom', path: [path], message });
    if (v.secret_needed && !v.secret) need('secret', 'Needed');
    if (v.secret && v.secret.length < 8) need('secret', 'At least 8 characters');
    if (v.kind === 'radius') {
      const servers = lines(v.servers).length;
      if (servers < 1 || servers > 4) need('servers', 'One to four servers, one a line');
    } else {
      if (!/^api-[a-z0-9]+\.(duosecurity|duofederal)\.com$/i.test(v.api_host))
        need('api_host', 'Such as api-1a2b3c4d.duosecurity.com');
      if (!v.client_id) need('client_id', 'Needed');
    }
  });
export type SecondStepValues = z.infer<typeof secondStepSchema>;

export const secondStepValues = (s: SecondStep | null): SecondStepValues => ({
  kind: s?.kind ?? 'radius',
  name: s?.name ?? '',
  enabled: s?.enabled ?? true,
  roles: s?.roles ?? [],
  send_name: s?.send_name ?? 'username',
  servers: (s?.servers ?? []).join('\n'),
  push_word: s?.push_word ?? '',
  timeout_seconds: s?.timeout_seconds ?? 30,
  api_host: s?.api_host ?? '',
  client_id: s?.client_id ?? '',
  secret: '',
  secret_needed: !s,
});

export const secondStepPayload = ({ secret_needed: _needed, ...v }: SecondStepValues): SecondStepPayload => ({
  ...v,
  servers: v.kind === 'radius' ? lines(v.servers) : [],
  secret: v.secret || null,
});
