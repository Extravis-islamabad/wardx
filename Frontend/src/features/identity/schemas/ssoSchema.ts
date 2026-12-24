import { z } from 'zod';
import { Role } from '@/constants/enums/auth';
import { roleChoice, rolePayload } from '@/features/identity/roleChoice';
import type { SsoKind, SsoProvider, SsoProviderPayload } from '@/services/identity-services';

export const SSO_KIND_LABEL = { oidc: 'OpenID Connect', saml: 'SAML 2.0' } as const;
export const SSO_KIND_OPTIONS = [
  { value: 'oidc', label: SSO_KIND_LABEL.oidc },
  { value: 'saml', label: SSO_KIND_LABEL.saml },
];

export const CLAIMS = {
  oidc: { claim_username: 'preferred_username', claim_email: 'email', claim_name: 'name', claim_groups: 'groups' },
  saml: { claim_username: '', claim_email: 'email', claim_name: 'name', claim_groups: 'groups' },
  /** What Microsoft Entra ID and AD FS call them in SAML. */
  microsoft: {
    claim_username: '',
    claim_email: 'http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress',
    claim_name: 'http://schemas.microsoft.com/identity/claims/displayname',
    claim_groups: 'http://schemas.microsoft.com/ws/2008/06/identity/claims/groups',
  },
} as const;

const claim = z.string().trim().max(200);

export const ssoFormSchema = z
  .object({
    name: z.string().trim().min(2, 'At least 2 characters').max(80),
    kind: z.enum(['oidc', 'saml']),
    enabled: z.boolean(),
    console_url: z
      .string()
      .trim()
      .regex(/^(https:\/\/[^/\s]+|http:\/\/(localhost|127\.0\.0\.1)(:\d+)?)\/?$/, 'Such as https://pamx.example.com'),
    issuer: z.string().trim().min(1, 'Needed').max(500),
    client_id: z.string().trim().max(255),
    /** Empty while the saved one stays. */
    client_secret: z.string().max(2000),
    secret_needed: z.boolean(),
    scopes: z.string().trim().max(300),
    ca_pem: z.string().max(50_000),
    sign_in_url: z.string().trim().max(1000),
    certificates: z.string().max(50_000),
    claim_username: claim,
    claim_email: claim,
    claim_name: claim,
    claim_groups: claim,
    /** `role` is a roleChoice: a built-in role or a custom one. */
    role_mappings: z.array(z.object({ group: z.string().trim().min(1, 'Needed').max(500), role: z.string().min(1) })),
    default_role: z.enum(Role).nullable(),
    link_existing: z.boolean(),
    mfa_done: z.boolean(),
    session_hours: z.number().int().min(1).max(168),
  })
  .superRefine((v, ctx) => {
    const need = (path: string, message: string) => ctx.addIssue({ code: 'custom', path: [path], message });
    if (v.kind === 'oidc') {
      if (!v.issuer.startsWith('https://')) need('issuer', 'Give an address that starts with https://');
      if (!v.client_id) need('client_id', 'Needed');
      if (v.secret_needed && !v.client_secret) need('client_secret', 'Needed');
      if (!v.claim_username) need('claim_username', 'Needed');
    } else {
      if (!v.sign_in_url.startsWith('https://')) need('sign_in_url', 'Give an address that starts with https://');
      if (!v.certificates.trim()) need('certificates', 'Needed');
    }
  });
export type SsoFormValues = z.infer<typeof ssoFormSchema>;

export const ssoFormValues = (p: SsoProvider | null): SsoFormValues => ({
  name: p?.name ?? '',
  kind: p?.kind ?? 'oidc',
  enabled: p?.enabled ?? true,
  console_url: p?.console_url ?? window.location.origin,
  issuer: p?.issuer ?? '',
  client_id: p?.client_id ?? '',
  client_secret: '',
  secret_needed: !p,
  scopes: p?.scopes ?? 'openid profile email',
  ca_pem: p?.ca_pem ?? '',
  sign_in_url: p?.sign_in_url ?? '',
  certificates: p?.certificates ?? '',
  claim_username: p?.claim_username ?? CLAIMS.oidc.claim_username,
  claim_email: p?.claim_email ?? CLAIMS.oidc.claim_email,
  claim_name: p?.claim_name ?? CLAIMS.oidc.claim_name,
  claim_groups: p?.claim_groups ?? CLAIMS.oidc.claim_groups,
  role_mappings: (p?.role_mappings ?? []).map((m) => ({
    group: m.group,
    role: roleChoice({ role: m.role ?? Role.USER, custom_role_id: m.custom_role_id }),
  })),
  default_role: p?.default_role ?? null,
  link_existing: p?.link_existing ?? false,
  mfa_done: p?.mfa_done ?? false,
  session_hours: p?.session_hours ?? 12,
});

export const ssoPayload = ({ secret_needed: _needed, ...v }: SsoFormValues): SsoProviderPayload => ({
  ...v,
  client_id: v.client_id || null,
  client_secret: (v.kind === 'oidc' && v.client_secret) || null,
  ca_pem: v.ca_pem.trim() || null,
  sign_in_url: v.sign_in_url || null,
  certificates: v.certificates.trim() || null,
  role_mappings: v.role_mappings.map((m) => ({ group: m.group, ...rolePayload(m.role) })),
});

/** What has to be typed in at the provider. */
export const ssoAddresses = (kind: SsoKind, consoleUrl: string): { label: string; value: string }[] => {
  const base = `${consoleUrl.replace(/\/+$/, '')}/api/v1/auth/sso`;
  return kind === 'oidc'
    ? [{ label: 'Redirect address', value: `${base}/callback` }]
    : [
        { label: 'Entity ID (audience)', value: `${base}/metadata` },
        { label: 'Reply address (ACS)', value: `${base}/acs` },
      ];
};
