/** Wraps /api/v1/extra-locks/*, /lock-password and the lock on a credential. */
import { apiClient } from '@/lib/apiClient';
import type { ApiResponse, UserBrief } from '@/types/api';

export interface ExtraLock {
  id: string;
  name: string;
  description: string | null;
  created_at: string;
  /** How many credentials are under it. */
  credentials: number;
  members: UserBrief[];
}

const BASE = 'extra-locks';
const PASSWORD = 'lock-password';

export const extraLocksService = {
  /** Whether you have set a lock password. */
  async hasPassword(): Promise<boolean> {
    return (await apiClient.get<ApiResponse<{ present: boolean }>>(PASSWORD)).data.data.present;
  },

  async setPassword(payload: { new: string; current?: string }): Promise<void> {
    await apiClient.put(PASSWORD, payload);
  },

  async forgetPassword(): Promise<void> {
    await apiClient.delete(PASSWORD);
  },

  async list(): Promise<ExtraLock[]> {
    return (await apiClient.get<ApiResponse<ExtraLock[]>>(BASE)).data.data;
  },

  /** Everybody who has a lock password, and so can be let in. */
  async people(): Promise<UserBrief[]> {
    return (await apiClient.get<ApiResponse<UserBrief[]>>(`${BASE}/people`)).data.data;
  },

  async create(payload: { name: string; description?: string; password: string }): Promise<void> {
    await apiClient.post(BASE, payload);
  },

  async remove(id: string): Promise<void> {
    await apiClient.delete(`${BASE}/${id}`);
  },

  async addMember(id: string, userId: string, password: string): Promise<void> {
    await apiClient.post(`${BASE}/${id}/members`, { user_id: userId, password });
  },

  async removeMember(id: string, userId: string): Promise<void> {
    await apiClient.delete(`${BASE}/${id}/members/${userId}`);
  },

  async lockAccount(accountId: string, lockId: string, password: string): Promise<void> {
    await apiClient.put(`accounts/${accountId}/extra-lock`, { lock_id: lockId, password });
  },

  /** With the lock password, or `discard`: without it, and the stored password is thrown away. */
  async unlockAccount(accountId: string, how: { password: string } | { discard: true }): Promise<void> {
    await apiClient.post(`accounts/${accountId}/extra-lock/remove`, how);
  },
};

export default extraLocksService;
