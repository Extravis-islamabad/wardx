/** Wraps /api/v1/mail-server and /mail-preferences: notifications by e-mail. */
import { apiClient } from '@/lib/apiClient';
import type { ApiResponse } from '@/types/api';

export type MailSecurity = 'starttls' | 'tls' | 'none';

interface MailServerBase {
  enabled: boolean;
  host: string;
  port: number;
  security: MailSecurity;
  ca_pem: string | null;
  username: string;
  from_address: string;
  from_name: string;
  /** Where the link in each message goes. */
  console_url: string;
  /** Messages say only that there is something, not what. */
  brief: boolean;
}

export interface MailServer extends MailServerBase {
  last_sent_at: string | null;
  last_problem: string | null;
  last_problem_at: string | null;
}

export interface MailServerPayload extends MailServerBase {
  /** A new one, or null to keep the one there is. */
  password: string | null;
}

export type MailTopic = 'to_decide' | 'my_requests' | 'reports' | 'events';
export type MailWishes = Record<MailTopic, boolean>;
/** `address` is null while the person is not mailed at all. */
export type MailPreferences = MailWishes & { address: string | null };

const SERVER = 'mail-server';
const PREFERENCES = 'mail-preferences';

export const mailService = {
  async server(): Promise<ApiResponse<MailServer | null>> {
    return (await apiClient.get<ApiResponse<MailServer | null>>(SERVER)).data;
  },
  async save(payload: MailServerPayload): Promise<ApiResponse<MailServer>> {
    return (await apiClient.put<ApiResponse<MailServer>>(SERVER, payload)).data;
  },
  async remove(): Promise<ApiResponse<null>> {
    return (await apiClient.delete<ApiResponse<null>>(SERVER)).data;
  },
  async test(): Promise<ApiResponse<null>> {
    return (await apiClient.post<ApiResponse<null>>(`${SERVER}/test`)).data;
  },
  async preferences(): Promise<ApiResponse<MailPreferences>> {
    return (await apiClient.get<ApiResponse<MailPreferences>>(PREFERENCES)).data;
  },
  async setPreferences(wishes: MailWishes): Promise<ApiResponse<MailPreferences>> {
    return (await apiClient.put<ApiResponse<MailPreferences>>(PREFERENCES, wishes)).data;
  },
};

export default mailService;
