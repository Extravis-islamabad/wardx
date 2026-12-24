/** Wraps /api/v1/personal/*: the signed-in user's own folder. Reading and revealing its
 *  entries goes through the accounts and check-outs services like any other. */
import { apiClient } from '@/lib/apiClient';
import type { ApiResponse } from '@/types/api';
import type { Account } from './accountsServices';

export interface PersonalEntryInput {
  name: string;
  address: string;
  username: string;
  description: string | null;
  /** Left out on a change: the password stays. */
  secret?: string;
}

const BASE = 'personal';

export const personalService = {
  /** Made on the first call. */
  async folder(): Promise<ApiResponse<{ id: string; name: string }>> {
    const { data } = await apiClient.put<ApiResponse<{ id: string; name: string }>>(`${BASE}/folder`);
    return data;
  },

  async create(payload: PersonalEntryInput): Promise<ApiResponse<Account>> {
    const { data } = await apiClient.post<ApiResponse<Account>>(`${BASE}/accounts`, payload);
    return data;
  },

  async update(id: string, payload: PersonalEntryInput): Promise<ApiResponse<Account>> {
    const { data } = await apiClient.patch<ApiResponse<Account>>(`${BASE}/accounts/${id}`, payload);
    return data;
  },

  async remove(id: string): Promise<ApiResponse<null>> {
    const { data } = await apiClient.delete<ApiResponse<null>>(`${BASE}/accounts/${id}`);
    return data;
  },
};

export default personalService;
