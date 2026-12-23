/** Wraps /api/v1/event-rules: what PAMX does by itself when something happens. */
import { apiClient } from '@/lib/apiClient';
import type { ApiResponse } from '@/types/api';

interface EventRuleBase {
  name: string;
  enabled: boolean;
  /** Audit actions, * for any text. */
  actions: string[];
  outcome: 'success' | 'failure' | null;
  safe_id: string | null;
  recipients: string[];
  change_password: boolean;
}

export interface EventRulePayload extends EventRuleBase {
  /** A new address, '' for none, or null to keep the one there is. */
  webhook_url: string | null;
}

export interface EventRule extends EventRuleBase {
  id: string;
  safe_name: string | null;
  /** The address itself is never sent back. */
  webhook_host: string | null;
  owner_name: string;
  match_count: number;
  last_matched_at: string | null;
  last_problem: string | null;
}

export interface WebhookTest {
  ok: boolean;
  problem: string | null;
}

const BASE = 'event-rules';

export const eventRulesService = {
  async list(): Promise<ApiResponse<EventRule[]>> {
    return (await apiClient.get<ApiResponse<EventRule[]>>(BASE)).data;
  },
  async save(id: string | null, payload: EventRulePayload): Promise<ApiResponse<EventRule>> {
    const { data } = id
      ? await apiClient.put<ApiResponse<EventRule>>(`${BASE}/${id}`, payload)
      : await apiClient.post<ApiResponse<EventRule>>(BASE, payload);
    return data;
  },
  async remove(id: string): Promise<ApiResponse<null>> {
    return (await apiClient.delete<ApiResponse<null>>(`${BASE}/${id}`)).data;
  },
  async test(id: string): Promise<ApiResponse<WebhookTest>> {
    return (await apiClient.post<ApiResponse<WebhookTest>>(`${BASE}/${id}/test`)).data;
  },
};

export default eventRulesService;
