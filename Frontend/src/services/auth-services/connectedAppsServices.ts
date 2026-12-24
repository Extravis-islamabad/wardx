/** Wraps /api/v1/auth/apps: apps the signed-in person connected to PAMX. */
import { apiClient } from '@/lib/apiClient';
import type { ApiResponse } from '@/types/api';

export interface ConnectedApp {
  id: string;
  kind: 'browser' | 'desktop';
  name: string;
  created_at: string;
  last_used_at: string | null;
  last_ip: string | null;
  ends_at: string | null;
}

export interface AppConnectPayload {
  kind: string;
  name: string;
  challenge: string;
  redirect: string;
}

const BASE = 'auth/apps';

export const connectedAppsService = {
  async list(): Promise<ConnectedApp[]> {
    return (await apiClient.get<ApiResponse<ConnectedApp[]>>(BASE)).data.data ?? [];
  },

  /** The code the app trades for its tokens. The page words a failure itself. */
  async connect(payload: AppConnectPayload): Promise<string> {
    return (await apiClient.post<ApiResponse<{ code: string }>>(BASE, payload, { skipErrorNotify: true })).data.data.code;
  },

  async disconnect(id: string): Promise<void> {
    await apiClient.delete(`${BASE}/${id}`);
  },
};

export default connectedAppsService;
