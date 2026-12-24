/** Wraps /api/v1/reports/custom: reports people put together themselves. */
import { apiClient } from '@/lib/apiClient';
import type { ApiResponse } from '@/types/api';

export type ColumnType = 'text' | 'number' | 'time' | 'yes_no' | 'list';

export interface ReportColumn {
  key: string;
  label: string;
  type: ColumnType;
  /** Everything it can be, when that is a short list. */
  choices: string[];
}

export interface ReportDataset {
  key: string;
  label: string;
  hint: string;
  columns: ReportColumn[];
}

export type FilterValue = boolean | number | string | string[] | null;

export interface ReportFilter {
  column: string;
  op: string;
  value: FilterValue;
}

export interface ReportDefinition {
  dataset: string;
  columns: string[];
  /** All of them have to hold. */
  filters: ReportFilter[];
  /** Rows with the same values become one, with how many there were. */
  count_alike: boolean;
  sort_by: string | null;
  descending: boolean;
  time_zone: string;
}

export interface CustomReportPayload {
  name: string;
  description: string | null;
  definition: ReportDefinition;
}

export interface CustomReport extends CustomReportPayload {
  id: string;
  owner_name: string;
  updated_at: string;
  /** How many schedules make it. */
  schedules: number;
}

export type ReportCell = string | number | boolean | string[] | null;

export interface ReportPreview {
  columns: ReportColumn[];
  rows: ReportCell[][];
  more: boolean;
}

const BASE = 'reports/custom';

export const customReportsService = {
  async datasets(): Promise<ApiResponse<ReportDataset[]>> {
    return (await apiClient.get<ApiResponse<ReportDataset[]>>(`${BASE}/datasets`)).data;
  },
  async list(): Promise<ApiResponse<CustomReport[]>> {
    return (await apiClient.get<ApiResponse<CustomReport[]>>(BASE)).data;
  },
  async save(id: string | null, payload: CustomReportPayload): Promise<ApiResponse<CustomReport>> {
    const { data } = id
      ? await apiClient.put<ApiResponse<CustomReport>>(`${BASE}/${id}`, payload)
      : await apiClient.post<ApiResponse<CustomReport>>(BASE, payload);
    return data;
  },
  async remove(id: string): Promise<ApiResponse<null>> {
    return (await apiClient.delete<ApiResponse<null>>(`${BASE}/${id}`)).data;
  },
  async preview(definition: ReportDefinition): Promise<ApiResponse<ReportPreview>> {
    return (await apiClient.post<ApiResponse<ReportPreview>>(`${BASE}/preview`, definition)).data;
  },
  async export(name: string, definition: ReportDefinition): Promise<Blob> {
    return (await apiClient.post<Blob>(`${BASE}/export`, { name, definition }, { responseType: 'blob' })).data;
  },
};

export default customReportsService;
