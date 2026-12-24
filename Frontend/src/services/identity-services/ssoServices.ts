/** Wraps /api/v1/sso-providers: identity providers people sign in through. */
import type { Role } from '@/constants/enums/auth';
import { apiClient } from '@/lib/apiClient';
import type { ApiResponse } from '@/types/api';

export type SsoKind = 'oidc' | 'saml';

export interface SsoRoleMapping {
  group: string;
  role?: Role | null;
  custom_role_id?: string | null;
}

interface SsoProviderBase {
  name: string;
  kind: SsoKind;
  enabled: boolean;
  console_url: string;
  /** OIDC: the issuer. SAML: the provider's entity ID. */
  issuer: string;
  client_id: string | null;
  scopes: string;
  ca_pem: string | null;
  sign_in_url: string | null;
  certificates: string | null;
  /** Names of claims or attributes; SAML without one for the user name takes the NameID. */
  claim_username: string;
  claim_email: string;
  claim_name: string;
  claim_groups: string;
  role_mappings: SsoRoleMapping[];
  /** null refuses whoever is in none of the groups. */
  default_role: Role | null;
  link_existing: boolean;
  mfa_done: boolean;
  session_hours: number;
}

export interface SsoProviderPayload extends SsoProviderBase {
  /** A new one, or null to keep the one there is. */
  client_secret: string | null;
}

export interface SsoProvider extends SsoProviderBase {
  id: string;
  last_problem: string | null;
  last_problem_at: string | null;
  people: number;
}

export interface SsoMetadata {
  issuer: string;
  sign_in_url: string;
  certificates: string;
}

const BASE = 'sso-providers';

export const ssoService = {
  async list(): Promise<ApiResponse<SsoProvider[]>> {
    return (await apiClient.get<ApiResponse<SsoProvider[]>>(BASE)).data;
  },
  async save(id: string | null, payload: SsoProviderPayload): Promise<ApiResponse<SsoProvider>> {
    const { data } = id
      ? await apiClient.put<ApiResponse<SsoProvider>>(`${BASE}/${id}`, payload)
      : await apiClient.post<ApiResponse<SsoProvider>>(BASE, payload);
    return data;
  },
  async remove(id: string): Promise<ApiResponse<null>> {
    return (await apiClient.delete<ApiResponse<null>>(`${BASE}/${id}`)).data;
  },
  async test(id: string): Promise<ApiResponse<{ message: string }>> {
    return (await apiClient.post<ApiResponse<{ message: string }>>(`${BASE}/${id}/test`)).data;
  },
  async readMetadata(xml: string): Promise<ApiResponse<SsoMetadata>> {
    return (await apiClient.post<ApiResponse<SsoMetadata>>(`${BASE}/metadata`, { xml })).data;
  },
};

export default ssoService;
