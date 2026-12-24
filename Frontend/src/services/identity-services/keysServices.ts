/** Wraps /api/v1/keys: the company's encryption keys. Versions and dates, never key material. */
import { apiClient } from '@/lib/apiClient';
import type { ApiResponse } from '@/types/api';

export type KeyPurpose = 'vault' | 'files' | 'audit';

export interface KeyStatus {
  purpose: KeyPurpose;
  /** Null: nothing needed this key yet, so it was not made. */
  version: number | null;
  created_at: string | null;
  older_versions: number;
  /** Secrets still under an older key; PAMX moves them by itself. */
  waiting: number;
  /** Versions still under a master key that is being replaced. */
  master_waiting: number;
}

export const keysService = {
  async list(): Promise<ApiResponse<KeyStatus[]>> {
    const { data } = await apiClient.get<ApiResponse<KeyStatus[]>>('keys');
    return data;
  },

  async rotate(purpose: KeyPurpose): Promise<ApiResponse<KeyStatus[]>> {
    const { data } = await apiClient.post<ApiResponse<KeyStatus[]>>(`keys/${purpose}/rotate`);
    return data;
  },
};

export default keysService;
