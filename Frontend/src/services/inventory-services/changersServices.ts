/** Wraps /api/v1/password-changers: what PAMX types on systems it has no built-in changer for. */
import { apiClient } from '@/lib/apiClient';
import type { ApiResponse } from '@/types/api';

export interface ScriptLine {
  send: string;
  /** Typed once this shows; null: at the prompt. */
  wait: string | null;
  /** The answer has to contain this, or the change stops. */
  must_show: string | null;
}

/** Discovery: the command that shows the accounts, and what one line of it looks like. */
export interface AccountsStep {
  send: string;
  line: string;
  /** A line with this in it is a privileged account. */
  admin: string | null;
}

export interface ChangerScript {
  prompt_ends: string;
  setup: string[];
  change: ScriptLine[];
  reset: ScriptLine[];
  save: ScriptLine[];
  errors: string[];
  success: string[];
  accounts?: AccountsStep | null;
}

export interface ChangerPayload {
  name: string;
  description: string | null;
  script: ChangerScript;
}

export interface PasswordChanger extends ChangerPayload {
  id: string;
  target_count: number;
}

const BASE = 'password-changers';

export const changersService = {
  async list(): Promise<ApiResponse<PasswordChanger[]>> {
    const { data } = await apiClient.get<ApiResponse<PasswordChanger[]>>(BASE);
    return data;
  },

  async create(payload: ChangerPayload): Promise<ApiResponse<PasswordChanger>> {
    const { data } = await apiClient.post<ApiResponse<PasswordChanger>>(BASE, payload);
    return data;
  },

  async update(id: string, payload: ChangerPayload): Promise<ApiResponse<PasswordChanger>> {
    const { data } = await apiClient.patch<ApiResponse<PasswordChanger>>(`${BASE}/${id}`, payload);
    return data;
  },

  async remove(id: string): Promise<ApiResponse<null>> {
    const { data } = await apiClient.delete<ApiResponse<null>>(`${BASE}/${id}`);
    return data;
  },
};

export default changersService;
