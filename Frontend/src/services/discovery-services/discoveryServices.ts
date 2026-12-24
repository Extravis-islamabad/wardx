/** Wraps /api/v1/discovery: scans, what they found, and the rules that act on it. */
import { apiClient } from '@/lib/apiClient';
import type { ApiResponse, PageQuery, Paginated } from '@/types/api';

export type SourceKind = 'network' | 'accounts';
export type FindingKind = 'target' | 'account';
export type FindingStatus = 'new' | 'imported' | 'ignored';
export type RuleAction = 'import' | 'ignore';

export interface SourcePayload {
  name: string;
  kind: SourceKind;
  cidrs: string[];
  ports: number[];
  account_id: string | null;
  /** The site the ranges are in; null: PAMX's own network. */
  site_id: string | null;
  interval_hours: number | null;
  enabled: boolean;
}

export interface Source extends SourcePayload {
  id: string;
  /** "root on app-01" */
  account_label: string | null;
  owner_name: string;
  due_at: string | null;
  started_at: string | null;
  last_run_at: string | null;
  last_ok: boolean | null;
  last_detail: string | null;
  new_count: number;
}

export interface Finding {
  id: string;
  source_name: string;
  kind: FindingKind;
  address: string;
  port: number;
  platform: string;
  protocol: string;
  username: string;
  privileged: boolean;
  detail: string | null;
  target_id: string | null;
  target_name: string | null;
  status: FindingStatus;
  first_seen_at: string;
  last_seen_at: string;
  /** The last scan did not see it any more. */
  gone: boolean;
}

export interface RulePayload {
  name: string;
  position: number;
  enabled: boolean;
  kind: FindingKind;
  platform: string | null;
  pattern: string;
  privileged_only: boolean;
  action: RuleAction;
  safe_id: string | null;
}

export interface Rule extends RulePayload {
  id: string;
  safe_name: string | null;
  owner_name: string;
}

const BASE = 'discovery';

export const discoveryService = {
  async sources(): Promise<ApiResponse<Source[]>> {
    return (await apiClient.get<ApiResponse<Source[]>>(`${BASE}/sources`)).data;
  },
  async saveSource(id: string | null, payload: SourcePayload): Promise<ApiResponse<Source>> {
    const { data } = id
      ? await apiClient.put<ApiResponse<Source>>(`${BASE}/sources/${id}`, payload)
      : await apiClient.post<ApiResponse<Source>>(`${BASE}/sources`, payload);
    return data;
  },
  async removeSource(id: string): Promise<ApiResponse<null>> {
    return (await apiClient.delete<ApiResponse<null>>(`${BASE}/sources/${id}`)).data;
  },
  async scan(id: string): Promise<ApiResponse<Source>> {
    return (await apiClient.post<ApiResponse<Source>>(`${BASE}/sources/${id}/scan`)).data;
  },
  async findings(params: PageQuery): Promise<Paginated<Finding>> {
    return (await apiClient.get<Paginated<Finding>>(`${BASE}/findings`, { params })).data;
  },
  async importFindings(
    ids: string[],
    safeId: string | null,
  ): Promise<ApiResponse<{ imported: number; problems: string[] }>> {
    const { data } = await apiClient.post<ApiResponse<{ imported: number; problems: string[] }>>(
      `${BASE}/findings/import`,
      { ids, safe_id: safeId },
    );
    return data;
  },
  async setStatus(ids: string[], status: 'new' | 'ignored'): Promise<ApiResponse<number>> {
    return (await apiClient.post<ApiResponse<number>>(`${BASE}/findings/status`, { ids, status })).data;
  },
  async rules(): Promise<ApiResponse<Rule[]>> {
    return (await apiClient.get<ApiResponse<Rule[]>>(`${BASE}/rules`)).data;
  },
  async saveRule(id: string | null, payload: RulePayload): Promise<ApiResponse<Rule>> {
    const { data } = id
      ? await apiClient.put<ApiResponse<Rule>>(`${BASE}/rules/${id}`, payload)
      : await apiClient.post<ApiResponse<Rule>>(`${BASE}/rules`, payload);
    return data;
  },
  async removeRule(id: string): Promise<ApiResponse<null>> {
    return (await apiClient.delete<ApiResponse<null>>(`${BASE}/rules/${id}`)).data;
  },
};

export default discoveryService;
