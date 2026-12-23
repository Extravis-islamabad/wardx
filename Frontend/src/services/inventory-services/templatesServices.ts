/** Wraps /api/v1/templates: the fields each kind of account has. */
import { apiClient } from '@/lib/apiClient';
import type { ApiResponse } from '@/types/api';

export type FieldKind = 'text' | 'notes' | 'url' | 'number' | 'choice';

export interface TemplateField {
  key: string;
  label: string;
  kind: FieldKind;
  /** Sealed in the vault; shown only with the password, on a check-out. */
  secret: boolean;
  required: boolean;
  help: string | null;
  options: string[];
}

export interface SecretTemplate {
  id: string;
  name: string;
  description: string | null;
  secret_type: string;
  fields: TemplateField[];
  account_count: number;
}

export interface TemplatePayload {
  name: string;
  description: string | null;
  secret_type: string;
  /** Without a key, the field is new. */
  fields: (Omit<TemplateField, 'key'> & { key?: string })[];
}

const BASE = 'templates';

export const templatesService = {
  async list(): Promise<ApiResponse<SecretTemplate[]>> {
    const { data } = await apiClient.get<ApiResponse<SecretTemplate[]>>(BASE);
    return data;
  },

  async create(payload: TemplatePayload): Promise<ApiResponse<SecretTemplate>> {
    const { data } = await apiClient.post<ApiResponse<SecretTemplate>>(BASE, payload);
    return data;
  },

  async update(id: string, payload: TemplatePayload): Promise<ApiResponse<SecretTemplate>> {
    const { data } = await apiClient.patch<ApiResponse<SecretTemplate>>(`${BASE}/${id}`, payload);
    return data;
  },

  async remove(id: string): Promise<ApiResponse<null>> {
    const { data } = await apiClient.delete<ApiResponse<null>>(`${BASE}/${id}`);
    return data;
  },
};

export default templatesService;
