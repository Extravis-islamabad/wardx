/** Wraps /api/v1/reports: the reports PAMX makes by itself, and their files. */
import { apiClient } from '@/lib/apiClient';
import type { ApiResponse, PageQuery, Paginated } from '@/types/api';

export type ReportKind = 'activity' | 'credential_use' | 'folder_access' | 'passwords' | 'custom';
export type Frequency = 'daily' | 'weekly' | 'monthly';

export interface SchedulePayload {
  name: string;
  kind: ReportKind;
  /** The custom report it makes, for kind `custom`. */
  custom_id: string | null;
  frequency: Frequency;
  /** Local hour in `time_zone`. */
  hour: number;
  /** 0 is Monday. */
  weekday: number;
  month_day: number;
  time_zone: string;
  enabled: boolean;
  recipients: string[];
}

export interface Schedule extends SchedulePayload {
  id: string;
  owner_name: string;
  due_at: string | null;
  started_at: string | null;
  last_run_at: string | null;
  last_ok: boolean | null;
  last_detail: string | null;
}

export interface ReportFile {
  id: string;
  schedule_id: string;
  name: string;
  kind: ReportKind;
  period_from: string | null;
  period_to: string;
  row_count: number;
  /** More rows matched than a report holds. */
  truncated: boolean;
  size_bytes: number;
  sha256: string;
  created_at: string;
}

export interface Reader {
  id: string;
  name: string;
}

const BASE = 'reports';

export const reportsService = {
  async schedules(): Promise<ApiResponse<Schedule[]>> {
    return (await apiClient.get<ApiResponse<Schedule[]>>(`${BASE}/schedules`)).data;
  },
  async save(id: string | null, payload: SchedulePayload): Promise<ApiResponse<Schedule>> {
    const { data } = id
      ? await apiClient.put<ApiResponse<Schedule>>(`${BASE}/schedules/${id}`, payload)
      : await apiClient.post<ApiResponse<Schedule>>(`${BASE}/schedules`, payload);
    return data;
  },
  async remove(id: string): Promise<ApiResponse<null>> {
    return (await apiClient.delete<ApiResponse<null>>(`${BASE}/schedules/${id}`)).data;
  },
  async run(id: string): Promise<ApiResponse<Schedule>> {
    return (await apiClient.post<ApiResponse<Schedule>>(`${BASE}/schedules/${id}/run`)).data;
  },
  async files(params: PageQuery): Promise<Paginated<ReportFile>> {
    return (await apiClient.get<Paginated<ReportFile>>(`${BASE}/files`, { params })).data;
  },
  async download(id: string): Promise<Blob> {
    return (await apiClient.get<Blob>(`${BASE}/files/${id}/download`, { responseType: 'blob' })).data;
  },
  async readers(): Promise<ApiResponse<Reader[]>> {
    return (await apiClient.get<ApiResponse<Reader[]>>(`${BASE}/readers`)).data;
  },
};

export default reportsService;
