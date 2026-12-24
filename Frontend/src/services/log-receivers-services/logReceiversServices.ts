/** Wraps /api/v1/log-receivers: SIEMs and log servers the audit trail is sent to. */
import { apiClient } from '@/lib/apiClient';
import type { ApiResponse } from '@/types/api';

export type LogTransport = 'udp' | 'tcp' | 'tls';
export type LogFormat = 'cef' | 'leef' | 'json';

interface LogReceiverBase {
  name: string;
  enabled: boolean;
  host: string;
  port: number;
  transport: LogTransport;
  format: LogFormat;
  /** Each message with its length before it, instead of a line end after it. */
  counted: boolean;
  ca_pem: string | null;
  with_views: boolean;
}

export interface LogReceiverPayload extends LogReceiverBase {
  /** Send the whole trail, not only what happens from now on. */
  from_start: boolean;
}

export interface LogReceiver extends LogReceiverBase {
  id: string;
  last_sent_at: string | null;
  failing_since: string | null;
  last_problem: string | null;
  /** Events it has not been sent yet. */
  waiting: number;
}

const BASE = 'log-receivers';

export const logReceiversService = {
  async list(): Promise<ApiResponse<LogReceiver[]>> {
    return (await apiClient.get<ApiResponse<LogReceiver[]>>(BASE)).data;
  },
  async save(id: string | null, payload: LogReceiverPayload): Promise<ApiResponse<LogReceiver>> {
    const { data } = id
      ? await apiClient.put<ApiResponse<LogReceiver>>(`${BASE}/${id}`, payload)
      : await apiClient.post<ApiResponse<LogReceiver>>(BASE, payload);
    return data;
  },
  async remove(id: string): Promise<ApiResponse<null>> {
    return (await apiClient.delete<ApiResponse<null>>(`${BASE}/${id}`)).data;
  },
  async test(id: string): Promise<ApiResponse<{ ok: boolean; problem: string | null }>> {
    return (await apiClient.post<ApiResponse<{ ok: boolean; problem: string | null }>>(`${BASE}/${id}/test`)).data;
  },
};

export default logReceiversService;
