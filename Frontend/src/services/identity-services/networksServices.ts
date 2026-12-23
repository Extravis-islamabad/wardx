/** Wraps /api/v1/sign-in-networks: where people may sign in from. */
import type { Role } from '@/constants/enums/auth';
import { apiClient } from '@/lib/apiClient';
import type { ApiResponse } from '@/types/api';

export interface SignInNetwork {
  id: string;
  name: string;
  description: string | null;
  /** Always ranges: a single address comes back as 10.1.2.3/32. */
  cidrs: string[];
  roles: Role[];
  custom_roles: string[];
  users: { id: string; username: string }[];
  updated_at: string;
}

export interface SignInNetworks {
  networks: SignInNetwork[];
  your_address: string | null;
}

export interface NetworkPayload {
  name: string;
  description: string | null;
  cidrs: string[];
  roles: Role[];
  custom_roles: string[];
  users: string[];
}

const BASE = 'sign-in-networks';

export const networksService = {
  async list(): Promise<ApiResponse<SignInNetworks>> {
    const { data } = await apiClient.get<ApiResponse<SignInNetworks>>(BASE);
    return data;
  },

  async create(payload: NetworkPayload): Promise<ApiResponse<SignInNetwork>> {
    const { data } = await apiClient.post<ApiResponse<SignInNetwork>>(BASE, payload);
    return data;
  },

  async update(id: string, payload: NetworkPayload): Promise<ApiResponse<SignInNetwork>> {
    const { data } = await apiClient.put<ApiResponse<SignInNetwork>>(`${BASE}/${id}`, payload);
    return data;
  },

  async remove(id: string): Promise<ApiResponse<null>> {
    const { data } = await apiClient.delete<ApiResponse<null>>(`${BASE}/${id}`);
    return data;
  },
};

export default networksService;
