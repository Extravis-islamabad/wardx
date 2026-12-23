/** Wraps /api/v1/tenants: the companies of this installation. */
import { apiClient } from '@/lib/apiClient';
import type { ApiResponse } from '@/types/api';

export type CompanyState = 'provisioning' | 'active' | 'suspended';

export interface Company {
  id: string;
  /** Typed at sign-in, and in front of the user name at the SSH gateway. */
  code: string;
  name: string;
  state: CompanyState;
  /** The company whose administrators manage this list. */
  is_default: boolean;
  created_at: string;
}

export interface CompanyInput {
  code: string;
  name: string;
  admin_username: string;
  admin_password: string;
}

const BASE = 'tenants';

export const companiesService = {
  async list(): Promise<ApiResponse<Company[]>> {
    const { data } = await apiClient.get<ApiResponse<Company[]>>(BASE);
    return data;
  },

  async create(payload: CompanyInput): Promise<ApiResponse<Company>> {
    const { data } = await apiClient.post<ApiResponse<Company>>(BASE, payload);
    return data;
  },

  async update(id: string, payload: { name?: string; suspended?: boolean }): Promise<ApiResponse<Company>> {
    const { data } = await apiClient.patch<ApiResponse<Company>>(`${BASE}/${id}`, payload);
    return data;
  },
};

export default companiesService;
