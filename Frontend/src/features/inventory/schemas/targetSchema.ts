import { z } from 'zod';
import { DEFAULT_PLATFORM, ORACLE, OTHER, Protocol, SAP } from '@/constants/enums/inventory';
import type { Target } from '@/services/inventory-services';

const HOST = /^(\*\.)?[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$/;

const webLoginSchema = z.object({
  path: z
    .string()
    .trim()
    .max(1000)
    .regex(/^(\/[!-~]*)?$/, 'Starts with / and has no spaces'),
  username_field: z.string().trim(),
  password_field: z.string().trim(),
  submit_button: z.string().trim(),
  hosts: z.array(z.string().regex(HOST, 'Host names only, like login.example.com')).max(30),
});

const NO_WEB_LOGIN = { path: '', username_field: '', password_field: '', submit_button: '', hosts: [] };

export const targetFormSchema = z.object({
  name: z.string().trim().min(1, 'Required').max(255),
  address: z.string().trim().min(1, 'Required').max(255),
  platform: z.string().min(1, 'Required'),
  protocol: z.enum(Protocol),
  port: z.number().int().min(1).max(65535).nullable(),
  description: z.string().max(2000).optional(),
  tags: z.array(z.string()),
  // Rotation: the per-target switch (off by default) and device caps on the password.
  rotation_allowed: z.boolean(),
  min_length: z.number().int().min(12).max(128).nullable(),
  max_length: z.number().int().min(12).max(128).nullable(),
  // MikroTik: the API-SSL port (null = 8729) and whether the device's API is TLS at all.
  api_port: z.number().int().min(1).max(65535).nullable(),
  api_tls: z.boolean(),
  /** Oracle: the service name. SAP: the client. */
  database: z.string().trim().max(128).regex(/^[A-Za-z0-9_$#.-]*$/, 'Letters, digits and _ $ # . - only'),
  web_login: webLoginSchema,
  site_id: z.string().nullable(),
  changer_id: z.string().nullable(),
});

/** Only targets of the platform Other, over SSH, use a written password changer. */
export const usesWrittenChanger = (t: { platform: string; protocol: string }) =>
  t.platform === OTHER && t.protocol === Protocol.SSH;

export type TargetFormValues = z.infer<typeof targetFormSchema>;

export const targetFormDefaults: TargetFormValues = {
  name: '',
  address: '',
  platform: DEFAULT_PLATFORM,
  protocol: Protocol.SSH,
  port: null,
  description: '',
  tags: [],
  rotation_allowed: false,
  min_length: null,
  max_length: null,
  api_port: null,
  api_tls: true,
  database: '',
  web_login: NO_WEB_LOGIN,
  site_id: null,
  changer_id: null,
};

export const targetFormValuesFrom = (target: Target | null | undefined): TargetFormValues =>
  target
    ? {
        name: target.name,
        address: target.address,
        platform: target.platform,
        protocol: target.protocol as Protocol,
        port: target.port ?? null,
        description: target.description ?? '',
        tags: target.tags ?? [],
        rotation_allowed: !!target.rotation_allowed,
        min_length: (target.policy_overrides?.min_length as number | undefined) ?? null,
        max_length: (target.policy_overrides?.max_length as number | undefined) ?? null,
        api_port: target.api_port ?? null,
        api_tls: target.api_tls !== false,
        database: target.database ?? '',
        site_id: target.site_id ?? null,
        changer_id: target.changer_id ?? null,
        web_login: {
          path: target.web_login?.path ?? '',
          username_field: target.web_login?.username_field ?? '',
          password_field: target.web_login?.password_field ?? '',
          submit_button: target.web_login?.submit_button ?? '',
          hosts: target.web_login?.hosts ?? [],
        },
      }
    : targetFormDefaults;

/** The API body: length caps travel as policy_overrides (other override keys are kept). */
export const targetPayloadFrom = (values: TargetFormValues, target?: Target | null) => {
  const { min_length, max_length, web_login, ...rest } = values;
  const overrides: Target['policy_overrides'] = { ...(target?.policy_overrides ?? {}) };
  delete overrides.min_length;
  delete overrides.max_length;
  if (min_length) overrides.min_length = min_length;
  if (max_length) overrides.max_length = max_length;
  return {
    ...rest,
    port: values.port ?? undefined,
    database: [ORACLE, SAP].includes(values.platform) && values.database ? values.database : null,
    changer_id: usesWrittenChanger(values) ? values.changer_id : null,
    policy_overrides: overrides,
    web_login: {
      path: web_login.path || null,
      username_field: web_login.username_field || null,
      password_field: web_login.password_field || null,
      submit_button: web_login.submit_button || null,
      hosts: web_login.hosts,
    },
  };
};
