/** Wraps /api/v1/second-step: the company's own system for the second step (RADIUS or Duo). */
import { apiClient } from '@/lib/apiClient';
import type { ApiResponse } from '@/types/api';

export type SecondStepKind = 'radius' | 'duo';

interface SecondStepBase {
  kind: SecondStepKind;
  name: string;
  enabled: boolean;
  /** Built-in roles by name, custom ones by id. Empty means everyone. */
  roles: string[];
  /** What the system knows people by. */
  send_name: 'username' | 'email';
  servers: string[];
  /** Sent instead of a code to have a RADIUS server ask the person's phone. */
  push_word: string;
  timeout_seconds: number;
  api_host: string;
  client_id: string;
}

export interface SecondStep extends SecondStepBase {
  last_problem: string | null;
  last_problem_at: string | null;
}

export interface SecondStepPayload extends SecondStepBase {
  /** A new one, or null to keep the one there is. */
  secret: string | null;
}

const BASE = 'second-step';

export const secondStepService = {
  async get(): Promise<ApiResponse<SecondStep | null>> {
    return (await apiClient.get<ApiResponse<SecondStep | null>>(BASE)).data;
  },
  async save(payload: SecondStepPayload): Promise<ApiResponse<SecondStep>> {
    return (await apiClient.put<ApiResponse<SecondStep>>(BASE, payload)).data;
  },
  async remove(): Promise<ApiResponse<null>> {
    return (await apiClient.delete<ApiResponse<null>>(BASE)).data;
  },
  async test(code: string): Promise<ApiResponse<{ message: string }>> {
    return (await apiClient.post<ApiResponse<{ message: string }>>(`${BASE}/test`, { code })).data;
  },
};

export default secondStepService;
