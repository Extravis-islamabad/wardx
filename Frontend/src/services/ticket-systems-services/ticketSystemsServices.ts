/** Wraps /api/v1/ticket-systems: where a folder's tickets are looked up. */
import { apiClient } from '@/lib/apiClient';
import type { ApiResponse } from '@/types/api';

export type TicketSystemKind = 'servicenow' | 'remedy';

/** Remedy: the form that holds the tickets starting with `prefix`, and its field names. */
export interface TicketForm {
  prefix: string;
  form: string;
  number_field: string;
  status_field: string;
  assignee_field: string | null;
  closed: string[];
  log_form: string;
}

interface TicketSystemBase {
  name: string;
  kind: TicketSystemKind;
  url: string;
  username: string;
  ca_pem: string | null;
  enabled: boolean;
  assigned_only: boolean;
  write_notes: boolean;
  /** Empty: BMC's own names. */
  forms: TicketForm[];
}

export interface TicketSystemPayload extends TicketSystemBase {
  /** A new one, or null to keep the one there is. */
  password: string | null;
}

export interface TicketSystem extends TicketSystemBase {
  id: string;
  last_problem: string | null;
  last_checked_at: string | null;
  folders: number;
}

export interface TicketSystemOption {
  id: string;
  name: string;
  enabled: boolean;
}

export interface TicketLookup {
  found: boolean;
  number: string | null;
  state: string | null;
  open: boolean | null;
  assignee: string | null;
  summary: string | null;
}

const BASE = 'ticket-systems';

export const ticketSystemsService = {
  async list(): Promise<ApiResponse<TicketSystem[]>> {
    return (await apiClient.get<ApiResponse<TicketSystem[]>>(BASE)).data;
  },
  async options(): Promise<ApiResponse<TicketSystemOption[]>> {
    return (await apiClient.get<ApiResponse<TicketSystemOption[]>>(`${BASE}/options`)).data;
  },
  async remedyForms(): Promise<ApiResponse<TicketForm[]>> {
    return (await apiClient.get<ApiResponse<TicketForm[]>>(`${BASE}/remedy-forms`)).data;
  },
  async save(id: string | null, payload: TicketSystemPayload): Promise<ApiResponse<TicketSystem>> {
    const { data } = id
      ? await apiClient.put<ApiResponse<TicketSystem>>(`${BASE}/${id}`, payload)
      : await apiClient.post<ApiResponse<TicketSystem>>(BASE, payload);
    return data;
  },
  async remove(id: string): Promise<ApiResponse<null>> {
    return (await apiClient.delete<ApiResponse<null>>(`${BASE}/${id}`)).data;
  },
  async lookUp(id: string, ticket: string): Promise<ApiResponse<TicketLookup>> {
    return (await apiClient.post<ApiResponse<TicketLookup>>(`${BASE}/${id}/test`, { ticket })).data;
  },
};

export default ticketSystemsService;
