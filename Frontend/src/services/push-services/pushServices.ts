/** Wraps /api/v1/push: notifications on the signed-in person's own devices. */
import { apiClient } from '@/lib/apiClient';
import type { ApiResponse } from '@/types/api';

export interface PushDevice {
  id: string;
  name: string;
  created_at: string;
  last_sent_at: string | null;
  last_problem: string | null;
}

export interface PushDevicePayload {
  name: string;
  endpoint: string;
  p256dh: string;
  auth: string;
  console_url: string;
}

const DEVICES = 'push/devices';

export const pushService = {
  async key(): Promise<string> {
    return (await apiClient.get<ApiResponse<{ public_key: string }>>('push/key')).data.data.public_key;
  },
  async devices(): Promise<PushDevice[]> {
    return (await apiClient.get<ApiResponse<PushDevice[]>>(DEVICES)).data.data ?? [];
  },
  async add(payload: PushDevicePayload): Promise<PushDevice> {
    return (await apiClient.post<ApiResponse<PushDevice>>(DEVICES, payload)).data.data;
  },
  async remove(id: string): Promise<void> {
    await apiClient.delete(`${DEVICES}/${id}`);
  },
  async test(id: string): Promise<void> {
    await apiClient.post(`${DEVICES}/${id}/test`);
  },
};

export default pushService;
