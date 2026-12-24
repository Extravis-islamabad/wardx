/** Wraps /api/v1/sessions/* and /api/v1/gateway/*: recorded gateway sessions. */
import { apiClient } from '@/lib/apiClient';
import type { ApiResponse, PageQuery, Paginated } from '@/types/api';
import {
  LIVE_NEXT_HEADER,
  LIVE_STATE_HEADER,
  RECORDING_ENCRYPTED_HEADER,
  RECORDING_INCOMPLETE_HEADER,
  RECORDING_VERIFIED_HEADER,
  type CommandVerdict,
  type SessionMode,
  type SessionStatus,
  type Transfer,
} from '@/constants/enums/sessions';

export interface GatewaySession {
  id: string;
  user_id: string;
  username: string;
  account_id: string | null;
  account_username: string;
  target_id: string | null;
  target_name: string;
  target_address: string;
  protocol: string;
  mode: SessionMode;
  exec_command: string | null;
  client_ip: string | null;
  gateway_node: string | null;
  status: SessionStatus;
  started_at: string;
  ended_at: string | null;
  close_reason: string | null;
  terminate_requested_at: string | null;
  has_recording: boolean;
  recording_sha256: string | null;
  recording_bytes: number | null;
  recording_encrypted: boolean;
  recording_incomplete: boolean;
  bytes_from_target: number;
  commands_count: number;
  blocked_count: number;
}

export interface SessionCommand {
  id: number;
  occurred_at: string;
  offset_seconds: number;
  command: string;
  verdict: CommandVerdict;
  rule_id: string | null;
}

/** A clipboard text or file that crossed a remote desktop. */
export interface SessionTransfer {
  id: number;
  occurred_at: string;
  offset_seconds: number;
  action: Transfer;
  file_name: string | null;
  size_bytes: number;
  sha256: string | null;
  completed: boolean;
}

export interface DesktopTicket {
  ticket: string;
  /** What may cross this desktop. */
  transfers: Transfer[];
  file_max_bytes: number;
}

export interface GatewayInfo {
  host: string;
  port: number;
  login_format: string;
  /** Remote desktops can be opened in the browser. */
  desktop: boolean;
  /** Web sites can be opened, signed in, in a browser on the server. */
  web: boolean;
  /** Remote desktops can be opened in an RDP client of one's own. */
  rdp_client: boolean;
}

/** What an RDP client connects with; the user name works once, within two minutes. */
export interface RdpClient {
  host: string;
  port: number;
  username: string;
}

export interface SessionRecording {
  /** An asciicast; for a remote desktop, a Guacamole recording as a Blob. */
  data: string | Blob;
  verified: boolean;
  /** Cut off by a lost gateway node: no final chunk and no final hash. */
  incomplete: boolean;
  /** Stored encrypted (false only for a legacy recording not yet migrated). */
  encrypted: boolean;
}

/** More of the recording of a session that still runs. */
export interface LivePart {
  data: ArrayBuffer;
  /** Where to go on from. */
  next: number;
  /** `more`: there is more already; `live`: ask again in a while. */
  state: 'live' | 'more' | 'ended';
}

const BASE = 'sessions';

export const gatewayService = {
  async info(): Promise<ApiResponse<GatewayInfo>> {
    const { data } = await apiClient.get<ApiResponse<GatewayInfo>>('gateway/info');
    return data;
  },
};

export const sessionsService = {
  async list(params: PageQuery): Promise<Paginated<GatewaySession>> {
    const { data } = await apiClient.get<Paginated<GatewaySession>>(BASE, { params });
    return data;
  },

  async commands(id: string): Promise<ApiResponse<SessionCommand[]>> {
    const { data } = await apiClient.get<ApiResponse<SessionCommand[]>>(`${BASE}/${id}/commands`);
    return data;
  },

  async transfers(id: string): Promise<ApiResponse<SessionTransfer[]>> {
    const { data } = await apiClient.get<ApiResponse<SessionTransfer[]>>(`${BASE}/${id}/transfers`);
    return data;
  },

  /** A one-use ticket the browser opens the remote desktop with, within seconds. */
  async desktopTicket(accountId: string): Promise<DesktopTicket> {
    const { data } = await apiClient.post<ApiResponse<DesktopTicket>>(`accounts/${accountId}/desktop`, undefined, {
      skipErrorNotify: true,
    });
    return data.data;
  },

  async rdpClient(accountId: string): Promise<RdpClient> {
    const { data } = await apiClient.post<ApiResponse<RdpClient>>(`accounts/${accountId}/desktop/client`);
    return data.data;
  },

  // The player renders a failed load in place of the recording.
  async recording(id: string, desktop: boolean): Promise<SessionRecording> {
    const r = await apiClient.get<string | Blob>(`${BASE}/${id}/recording`, {
      responseType: desktop ? 'blob' : 'text',
      skipErrorNotify: true,
    });
    return {
      data: r.data,
      verified: r.headers[RECORDING_VERIFIED_HEADER] === 'true',
      incomplete: r.headers[RECORDING_INCOMPLETE_HEADER] === 'true',
      encrypted: r.headers[RECORDING_ENCRYPTED_HEADER] === 'true',
    };
  },

  /** Goes on the audit trail; `live` answers only whoever did this. */
  async watch(id: string): Promise<void> {
    await apiClient.post(`${BASE}/${id}/watch`, undefined, { skipErrorNotify: true });
  },

  async live(id: string, start: number, signal: AbortSignal): Promise<LivePart> {
    const r = await apiClient
      .get<ArrayBuffer>(`${BASE}/${id}/live`, {
        params: { start },
        responseType: 'arraybuffer',
        signal,
        skipErrorNotify: true,
      })
      .catch((e) => {
        // The server's words for a failure come as bytes too.
        if (e?.response?.data instanceof ArrayBuffer) {
          try {
            e.response.data = JSON.parse(new TextDecoder().decode(e.response.data));
          } catch {
            // Not from PAMX itself: the plain error has to do.
          }
        }
        throw e;
      });
    return { data: r.data, next: Number(r.headers[LIVE_NEXT_HEADER]), state: r.headers[LIVE_STATE_HEADER] };
  },

  async message(id: string, text: string): Promise<ApiResponse<null>> {
    return (await apiClient.post<ApiResponse<null>>(`${BASE}/${id}/message`, { text })).data;
  },

  async terminate(id: string): Promise<ApiResponse<GatewaySession>> {
    const { data } = await apiClient.post<ApiResponse<GatewaySession>>(`${BASE}/${id}/terminate`);
    return data;
  },
};

export default sessionsService;
