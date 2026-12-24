/** Wraps /api/v1/sites/*: networks PAMX reaches through an engine there. */
import { apiClient } from '@/lib/apiClient';
import type { ApiResponse } from '@/types/api';

export interface SiteEngine {
  id: string;
  name: string;
  fingerprint: string;
  online: boolean;
  connected_at: string | null;
  last_seen_at: string | null;
  remote_address: string | null;
}

export interface SitePayload {
  name: string;
  description: string | null;
  is_active: boolean;
}

export interface Site extends SitePayload {
  id: string;
  online: boolean;
  target_count: number;
  engines: SiteEngine[];
}

export interface EngineSetup {
  login: string;
  host: string;
  port: number;
  /** A known_hosts line; null until a gateway has started. */
  known_host: string | null;
}

const BASE = 'sites';

export const sitesService = {
  async list(): Promise<ApiResponse<Site[]>> {
    const { data } = await apiClient.get<ApiResponse<Site[]>>(BASE);
    return data;
  },

  async save(id: string | null, payload: SitePayload): Promise<ApiResponse<Site>> {
    const { data } = id
      ? await apiClient.put<ApiResponse<Site>>(`${BASE}/${id}`, payload)
      : await apiClient.post<ApiResponse<Site>>(BASE, payload);
    return data;
  },

  async remove(id: string): Promise<ApiResponse<null>> {
    const { data } = await apiClient.delete<ApiResponse<null>>(`${BASE}/${id}`);
    return data;
  },

  async addEngine(id: string, payload: { name: string; public_key: string }): Promise<ApiResponse<Site>> {
    const { data } = await apiClient.post<ApiResponse<Site>>(`${BASE}/${id}/engines`, payload);
    return data;
  },

  async removeEngine(id: string, engineId: string): Promise<ApiResponse<Site>> {
    const { data } = await apiClient.delete<ApiResponse<Site>>(`${BASE}/${id}/engines/${engineId}`);
    return data;
  },

  async setup(id: string, engineId: string): Promise<ApiResponse<EngineSetup>> {
    const { data } = await apiClient.get<ApiResponse<EngineSetup>>(`${BASE}/${id}/engines/${engineId}/setup`);
    return data;
  },
};

export default sitesService;
