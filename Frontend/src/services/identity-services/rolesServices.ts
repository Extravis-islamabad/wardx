/** Wraps /api/v1/roles/*: built-in and custom roles. */
import { apiClient } from '@/lib/apiClient';
import type { ApiResponse } from '@/types/api';
import type { Role } from '@/constants/enums/auth';

export interface RoleInfo {
  /** Custom roles have an id; built-in ones have a key. */
  id: string | null;
  key: Role | null;
  name: string;
  description: string | null;
  permissions: string[];
  requires_mfa: boolean;
  user_count: number;
  updated_at: string | null;
}

export interface PermissionInfo {
  codename: string;
  module: string;
  label: string;
  description: string;
  requires: string[];
}

export interface RolePayload {
  name: string;
  description: string | null;
  permissions: string[];
  requires_mfa: boolean;
}

const BASE = 'roles';

export const rolesService = {
  async list(): Promise<ApiResponse<RoleInfo[]>> {
    const { data } = await apiClient.get<ApiResponse<RoleInfo[]>>(BASE);
    return data;
  },

  async catalog(): Promise<ApiResponse<PermissionInfo[]>> {
    const { data } = await apiClient.get<ApiResponse<PermissionInfo[]>>(`${BASE}/catalog`);
    return data;
  },

  async create(payload: RolePayload): Promise<ApiResponse<RoleInfo>> {
    const { data } = await apiClient.post<ApiResponse<RoleInfo>>(BASE, payload);
    return data;
  },

  async update(id: string, payload: RolePayload): Promise<ApiResponse<RoleInfo>> {
    const { data } = await apiClient.patch<ApiResponse<RoleInfo>>(`${BASE}/${id}`, payload);
    return data;
  },

  async remove(id: string): Promise<ApiResponse<null>> {
    const { data } = await apiClient.delete<ApiResponse<null>>(`${BASE}/${id}`);
    return data;
  },
};

export default rolesService;
