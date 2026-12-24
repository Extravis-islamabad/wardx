/** Wraps /api/v1/auth/*: sign-in, MFA and the signed-in user. */
import { apiClient } from '@/lib/apiClient';
import type { ApiResponse } from '@/types/api';
import type { AuthSource, Role } from '@/constants/enums/auth';

export interface TokenPair {
  access_token: string;
  refresh_token: string;
  token_type: string;
  expires_in: number;
}

export interface User {
  id: string;
  username: string;
  email: string | null;
  full_name: string | null;
  /** The built-in role; 'user' when a custom role is set. */
  role: Role;
  custom_role_id: string | null;
  custom_role_name: string | null;
  is_active: boolean;
  locked_until: string | null;
  last_login_at: string | null;
  auth_source: AuthSource;
  disabled_reason: string | null;
  created_at: string;
  /** Direct per-user grants (break-glass); filled in on /auth/me and the users list. */
  direct_permissions?: string[];
  /** MFA state, on the users list. */
  mfa_enabled?: boolean | null;
  /** Effective permission codenames, on /auth/me only. */
  permissions?: string[];
  /** The company they are signed in to, on /auth/me only. */
  company_code?: string;
  company_name?: string;
}

/** `push` and `passcode` are those of the company's own system. */
export type MfaMethod = 'app' | 'key' | 'push' | 'passcode';

/** What a security key is asked to sign: WebAuthn's options as JSON. */
export interface KeyAsk {
  challenge_id: string;
  options: Record<string, unknown>;
}

export interface KeyAnswer {
  challenge_id: string;
  response: Record<string, unknown>;
}

/** That the person has their second step at hand. */
export type MfaProof = { code: string } | { key: KeyAnswer };

export interface SecurityKey {
  id: string;
  name: string;
  host: string;
  created_at: string;
  last_used_at: string | null;
}

export interface LoginResult {
  access_token: string | null;
  refresh_token: string | null;
  token_type: string;
  expires_in: number | null;
  mfa_required: boolean;
  mfa_token: string | null;
  /** What the person can answer with, beside a recovery code. */
  mfa_methods: MfaMethod[];
  /** What the company's own system for this is called, and what it asks for next. */
  mfa_provider: string | null;
  mfa_prompt: string | null;
  mfa_enrollment_required: boolean;
}

export interface SsoOption {
  id: string;
  name: string;
}

export interface GatewayPassword {
  password: string;
  expires_at: string;
}

export interface MfaStatus {
  /** On: with an app, security keys, or both. */
  enabled: boolean;
  app: boolean;
  pending: boolean;
  required: boolean;
  recovery_codes_left: number;
  /** The company's own system, if it is there for this person. */
  provider: string | null;
}

export interface MfaSetup {
  secret: string;
  otpauth_uri: string;
}

export interface MfaEnableResult {
  recovery_codes: string[];
  tokens: TokenPair | null;
}

export interface RecoveryCodes {
  recovery_codes: string[];
}

const BASE = 'auth';

export const authService = {
  // Sign-in failures render inline on the login card, so they skip the toast.
  /** Whether the form must ask for a company (more than one shares this installation). */
  async options(): Promise<ApiResponse<{ ask_company: boolean }>> {
    const { data } = await apiClient.get<ApiResponse<{ ask_company: boolean }>>(`${BASE}/options`, {
      skipErrorNotify: true,
    });
    return data;
  },

  async login(username: string, password: string, company?: string): Promise<ApiResponse<LoginResult>> {
    const { data } = await apiClient.post<ApiResponse<LoginResult>>(
      `${BASE}/login`,
      { username, password, company: company || undefined },
      { skipErrorNotify: true },
    );
    return data;
  },

  /** The identity providers of a company, for the sign-in page. */
  async ssoOptions(company: string): Promise<ApiResponse<SsoOption[]>> {
    const { data } = await apiClient.get<ApiResponse<SsoOption[]>>(`${BASE}/sso`, {
      params: { company: company || undefined },
      skipErrorNotify: true,
    });
    return data;
  },

  /** Where to send the browser; `challenge` is the hash of a secret that stays here. */
  async ssoStart(id: string, challenge: string, company: string): Promise<ApiResponse<{ url: string }>> {
    const { data } = await apiClient.post<ApiResponse<{ url: string }>>(
      `${BASE}/sso/${id}/start`,
      { challenge, company: company || undefined },
      { skipErrorNotify: true },
    );
    return data;
  },

  async ssoFinish(code: string, verifier: string): Promise<ApiResponse<LoginResult>> {
    const { data } = await apiClient.post<ApiResponse<LoginResult>>(
      `${BASE}/sso/finish`,
      { code, verifier },
      { skipErrorNotify: true },
    );
    return data;
  },

  /** Stands for your password at the SSH gateway: once, for minutes, from here. */
  async gatewayPassword(): Promise<ApiResponse<GatewayPassword>> {
    return (await apiClient.post<ApiResponse<GatewayPassword>>(`${BASE}/gateway-password`)).data;
  },

  async mfaVerify(mfa_token: string, proof: MfaProof | { push: true }): Promise<ApiResponse<LoginResult>> {
    const { data } = await apiClient.post<ApiResponse<LoginResult>>(
      `${BASE}/mfa/verify`,
      { mfa_token, ...proof },
      { skipErrorNotify: true },
    );
    return data;
  },

  async mfaBeginKey(mfa_token: string): Promise<ApiResponse<KeyAsk>> {
    const { data } = await apiClient.post<ApiResponse<KeyAsk>>(
      `${BASE}/mfa/verify/key`,
      { mfa_token },
      { skipErrorNotify: true },
    );
    return data;
  },

  async me(): Promise<ApiResponse<User>> {
    const { data } = await apiClient.get<ApiResponse<User>>(`${BASE}/me`);
    return data;
  },

  // The session is cleared whatever the server says; a failed logout has nothing to show.
  async logout(): Promise<ApiResponse<null>> {
    const { data } = await apiClient.post<ApiResponse<null>>(`${BASE}/logout`, undefined, { skipErrorNotify: true });
    return data;
  },

  async changePassword(current_password: string, new_password: string): Promise<ApiResponse<TokenPair>> {
    const { data } = await apiClient.post<ApiResponse<TokenPair>>(`${BASE}/change-password`, {
      current_password,
      new_password,
    });
    return data;
  },
};

export const mfaService = {
  async status(): Promise<ApiResponse<MfaStatus>> {
    const { data } = await apiClient.get<ApiResponse<MfaStatus>>(`${BASE}/mfa`);
    return data;
  },

  async setup(proof?: MfaProof): Promise<ApiResponse<MfaSetup>> {
    const { data } = await apiClient.post<ApiResponse<MfaSetup>>(`${BASE}/mfa/setup`, proof);
    return data;
  },

  async enable(code: string): Promise<ApiResponse<MfaEnableResult>> {
    const { data } = await apiClient.post<ApiResponse<MfaEnableResult>>(`${BASE}/mfa/enable`, { code });
    return data;
  },

  async regenerateRecoveryCodes(proof: MfaProof): Promise<ApiResponse<RecoveryCodes>> {
    const { data } = await apiClient.post<ApiResponse<RecoveryCodes>>(`${BASE}/mfa/recovery-codes`, proof);
    return data;
  },

  async keys(): Promise<ApiResponse<SecurityKey[]>> {
    return (await apiClient.get<ApiResponse<SecurityKey[]>>(`${BASE}/mfa/keys`)).data;
  },

  async beginKey(proof?: MfaProof): Promise<ApiResponse<KeyAsk>> {
    return (await apiClient.post<ApiResponse<KeyAsk>>(`${BASE}/mfa/keys/begin`, proof)).data;
  },

  async addKey(name: string, answer: KeyAnswer): Promise<ApiResponse<MfaEnableResult>> {
    return (await apiClient.post<ApiResponse<MfaEnableResult>>(`${BASE}/mfa/keys`, { name, ...answer })).data;
  },

  async removeKey(id: string, proof: MfaProof): Promise<ApiResponse<null>> {
    return (await apiClient.post<ApiResponse<null>>(`${BASE}/mfa/keys/${id}/remove`, proof)).data;
  },

  /** Asks a key to confirm a change; its answer goes with the change. */
  async confirm(): Promise<ApiResponse<KeyAsk>> {
    return (await apiClient.post<ApiResponse<KeyAsk>>(`${BASE}/mfa/confirm`)).data;
  },

  async disable(proof: MfaProof): Promise<ApiResponse<null>> {
    const { data } = await apiClient.post<ApiResponse<null>>(`${BASE}/mfa/disable`, proof);
    return data;
  },
};

export default authService;
