/** Wraps /api/v1/audit/*: the hash-chained audit trail. */
import { apiClient } from '@/lib/apiClient';
import type { ApiResponse, PageQuery, Paginated } from '@/types/api';

export interface AuditEvent {
  seq: number;
  id: string;
  occurred_at: string;
  actor_id: string | null;
  actor_name: string | null;
  action: string;
  object_type: string | null;
  object_id: string | null;
  /** What the object is called now; null when it is gone. */
  object_name: string | null;
  outcome: string;
  source_ip: string | null;
  details: Record<string, unknown>;
  hash: string;
}

export interface ChainVerification {
  ok: boolean;
  checked: number;
  broken_at_seq: number | null;
  reason: string | null;
}

/** ISO times; `until` is exclusive. */
export interface AuditFilters {
  search?: string;
  outcome?: string;
  hide_views?: true;
  since?: string;
  until?: string;
}

const BASE = 'audit';

export const auditService = {
  async list(params: PageQuery): Promise<Paginated<AuditEvent>> {
    const { data } = await apiClient.get<Paginated<AuditEvent>>(`${BASE}/events`, { params });
    return data;
  },

  /** The newest 50,000 matching events as CSV. The export is audited too. */
  async export(filters: AuditFilters): Promise<Blob> {
    const { data } = await apiClient.get<Blob>(`${BASE}/export`, { params: filters, responseType: 'blob' });
    return data;
  },

  // The page renders the verification failure as a banner.
  async verify(): Promise<ApiResponse<ChainVerification>> {
    const { data } = await apiClient.post<ApiResponse<ChainVerification>>(`${BASE}/verify`, undefined, {
      skipErrorNotify: true,
    });
    return data;
  },
};

export default auditService;
