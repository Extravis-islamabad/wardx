/** Wraps /api/v1/accounts/:id/dependencies: what runs as an account and gets its new password. */
import { apiClient } from '@/lib/apiClient';
import type { ApiResponse } from '@/types/api';

export type DependencyKind = 'service' | 'task' | 'app_pool';
export type DependencyStatus = 'up_to_date' | 'waiting' | 'failed';

export interface Use {
  kind: DependencyKind;
  name: string;
}

export interface Dependency extends Use {
  id: string;
  target_id: string;
  target_name: string;
  /** Who PAMX signs in as there; null when that account was deleted. */
  via_account_id: string | null;
  via_username: string | null;
  restart: boolean;
  status: DependencyStatus;
  detail: string | null;
  updated_at: string | null;
}

export interface DependencyHost {
  target_id: string;
  via_account_id: string;
}

const base = (accountId: string) => `accounts/${accountId}/dependencies`;

export const dependenciesService = {
  async list(accountId: string): Promise<ApiResponse<Dependency[]>> {
    const { data } = await apiClient.get<ApiResponse<Dependency[]>>(base(accountId));
    return data;
  },

  /** Signs in to the computer and looks. */
  async find(accountId: string, host: DependencyHost): Promise<ApiResponse<{ found: Use[]; unread: string[] }>> {
    const { data } = await apiClient.post<ApiResponse<{ found: Use[]; unread: string[] }>>(
      `${base(accountId)}/find`,
      host,
    );
    return data;
  },

  async add(
    accountId: string,
    payload: DependencyHost & { uses: Use[]; restart: boolean },
  ): Promise<ApiResponse<Dependency[]>> {
    const { data } = await apiClient.post<ApiResponse<Dependency[]>>(base(accountId), payload);
    return data;
  },

  async setRestart(accountId: string, id: string, restart: boolean): Promise<ApiResponse<Dependency[]>> {
    const { data } = await apiClient.patch<ApiResponse<Dependency[]>>(`${base(accountId)}/${id}`, { restart });
    return data;
  },

  async updateNow(accountId: string, id: string): Promise<ApiResponse<Dependency[]>> {
    const { data } = await apiClient.post<ApiResponse<Dependency[]>>(`${base(accountId)}/${id}/update`);
    return data;
  },

  async remove(accountId: string, id: string): Promise<ApiResponse<null>> {
    const { data } = await apiClient.delete<ApiResponse<null>>(`${base(accountId)}/${id}`);
    return data;
  },
};

export default dependenciesService;
