/** Wraps /api/v1/accounts/{id}/files: files kept with an account. They are read with a check-out. */
import { apiClient } from '@/lib/apiClient';
import type { ApiResponse } from '@/types/api';

export interface AccountFile {
  id: string;
  name: string;
  size: number;
  sha256: string;
  uploaded_by: string | null;
  created_at: string;
}

export const MAX_FILE_BYTES = 10 * 1024 * 1024;

const base = (accountId: string) => `accounts/${accountId}/files`;

export const accountFilesService = {
  async list(accountId: string): Promise<AccountFile[]> {
    return (await apiClient.get<ApiResponse<AccountFile[]>>(base(accountId))).data.data ?? [];
  },

  async add(accountId: string, file: File): Promise<void> {
    await apiClient.post(base(accountId), file, {
      params: { name: file.name },
      headers: { 'Content-Type': 'application/octet-stream' },
    });
  },

  async remove(accountId: string, fileId: string): Promise<void> {
    await apiClient.delete(`${base(accountId)}/${fileId}`);
  },
};

export default accountFilesService;
