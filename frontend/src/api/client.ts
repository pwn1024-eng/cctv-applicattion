// API client. The access token lives in memory only; the refresh token is an
// HttpOnly cookie the script cannot read. Device credentials are write-only.

const BASE = '/api/v1';

export interface User { id: string; email: string; role: string; is_active: boolean; site_ids?: string[] }
export interface Site { id: string; name: string; address?: string | null; timezone?: string; allowed_cidrs?: string[] }
export interface StreamInfo { label: string; codec: string | null; width: number | null; height: number | null; fps: number | null; audio_codec?: string | null; needs_transcode?: boolean }
export interface Camera {
  id: string; name: string; site_id: string; recorder_id: string | null; channel_no: number | null; host: string;
  status: string; needs_transcode: boolean; enabled: boolean; verified: boolean; adapter: string | null; streams: StreamInfo[];
  playback?: boolean; last_seen_at?: string | null; port?: number | null;
}
export interface Recorder { id: string; name: string; site_id: string; host: string; port?: number | null; status: string; adapter: string | null; vendor: string | null; max_concurrent_streams: number; channel_count: number }
export interface Attempt { adapter: string; ok: boolean; reason_code: string; message: string; duration_ms: number }
export interface ReportChannel { channel_no: number; name: string; online: boolean | null; streams: StreamInfo[] }
export interface ConnectionReport {
  ok: boolean; reason_code: string; message: string; remediation: string; selected: { adapter: string; protocol: string } | null;
  attempts: Attempt[]; open_ports: number[]; channels: ReportChannel[]; warnings: string[];
}
export interface MediaSession { whep_url: string; hls_url: string; token: string; expires_in: number; quality: string; needs_transcode: boolean }
export interface AuditRow { id: number; at: string; actor_id: string | null; actor_ip: string | null; action: string; target_type: string | null; target_id: string | null; outcome: string; detail: Record<string, unknown> }
export interface FleetStatus { total: number; summary: Record<string, number>; cameras: Record<string, string> }

// ---- Recording (storage profiles and per-device-group settings; secrets are write-only) ----
export type StorageKind = 'local' | 's3' | 'azure' | 'gcs';
export interface StorageProfile {
  id: string; name: string; kind: StorageKind; config: Record<string, string | number | boolean | undefined>; has_credentials: boolean;
  last_error: string | null; last_error_at: string | null; segments: number; size_bytes: number; groups: number;
  folder?: string | null;   // local storage: the full folder on the server's computer
}
export interface RecordingSettings {
  storage_profile_id: string; enabled: boolean; stream: 'main' | 'sub'; retention_days: number;
  backup_storage_profile_id?: string | null;   // a second copy of every recording
  segment_minutes?: number | null;             // null = the server's default file length
  record_format?: 'mp4' | 'ts'; timelapse_speed?: 1 | 2 | 4 | 8;
}
export interface GroupRecording extends Omit<RecordingSettings, 'stream'> {
  stream: 'main' | 'sub'; recorded_cameras: number; not_recorded: Record<string, number>;
}
export interface RecordingGroupRow { group_id: string; name: string; cameras: number; recording: GroupRecording | null }

export class ApiError extends Error {
  constructor(public status: number, public reasonCode: string, message: string, public detail?: any) {
    super(message);
  }
}

let accessToken: string | null = null;
let refreshInFlight: Promise<User | null> | null = null;
let onSessionLost: () => void = () => {};
let singleUser = false;

/** True when the server runs with one fixed admin account (no user management). */
export const isSingleUser = () => singleUser;

export function setOnSessionLost(fn: () => void) { onSessionLost = fn; }

async function send(method: string, path: string, body?: unknown): Promise<Response> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (accessToken) headers['Authorization'] = `Bearer ${accessToken}`;
  return fetch(BASE + path, { method, headers, credentials: 'same-origin', body: body === undefined ? undefined : JSON.stringify(body) });
}

async function toError(r: Response): Promise<ApiError> {
  let detail: any = null;
  try { detail = (await r.json()).detail; } catch { /* not JSON */ }
  if (Array.isArray(detail)) {  // FastAPI validation errors
    return new ApiError(r.status, 'VALIDATION', detail.map((d: any) => `${(d.loc || []).slice(1).join('.')}: ${d.msg}`).join('; '));
  }
  return new ApiError(r.status, detail?.reason_code || 'ERROR', detail?.message || `Request failed (${r.status})`, detail);
}

/** Exchange the refresh cookie for a new access token. Single-flight: refresh tokens rotate, so
 *  two parallel refreshes would look like token reuse and revoke the session. */
export function refreshSession(): Promise<User | null> {
  if (!refreshInFlight) {
    refreshInFlight = (async () => {
      try {
        const r = await send('POST', '/auth/refresh');
        if (!r.ok) { accessToken = null; return null; }
        const data = await r.json();
        accessToken = data.access_token;
        singleUser = !!data.single_user;
        return data.user as User;
      } catch { return null; } finally { refreshInFlight = null; }
    })();
  }
  return refreshInFlight;
}

export async function api<T = any>(method: string, path: string, body?: unknown): Promise<T> {
  let r = await send(method, path, body);
  if (r.status === 401 && !path.startsWith('/auth/login')) {
    if (await refreshSession()) r = await send(method, path, body);
    else { onSessionLost(); throw new ApiError(401, 'UNAUTHENTICATED', 'Your session has ended. Please sign in again.'); }
  }
  if (!r.ok) throw await toError(r);
  return r.json();
}

export async function login(email: string, password: string): Promise<User> {
  const data = await api<{ access_token: string; user: User; single_user?: boolean }>('POST', '/auth/login', { email, password });
  accessToken = data.access_token;
  singleUser = !!data.single_user;
  return data.user;
}

export async function logout(): Promise<void> {
  try { await api('POST', '/auth/logout'); } catch { /* already gone */ }
  accessToken = null;
}

// ---- Device groups ----
// The server has no group table, so groups live in the signed-in user's saved dashboard layout
// (GET/PUT /dashboards), next to the wall's favourites. Saving merges into the stored layout so the
// favourites and grid choice written elsewhere are never lost.
export interface DeviceGroup { id: string; name: string; description: string; camera_ids: string[] }

export function groupsFromLayout(layout: any): DeviceGroup[] {
  if (!Array.isArray(layout?.groups)) return [];
  return layout.groups.filter((g: any) => g && typeof g.id === 'string' && typeof g.name === 'string').map((g: any) => ({
    id: g.id, name: g.name, description: typeof g.description === 'string' ? g.description : '',
    camera_ids: Array.isArray(g.camera_ids) ? g.camera_ids.filter((x: unknown) => typeof x === 'string') : [],
  }));
}

export async function loadGroups(): Promise<DeviceGroup[]> {
  const d = await api<{ layout?: unknown }>('GET', '/dashboards');
  return groupsFromLayout(d.layout);
}

/** Merges `patch` into the saved layout (read fresh first), optionally also setting the wall's grid size. */
export async function saveLayout(patch: Record<string, unknown>, grid?: { cols: number; rows: number }): Promise<void> {
  const d = await api<{ name: string; grid_cols: number; grid_rows: number; layout?: Record<string, unknown> }>('GET', '/dashboards');
  await api('PUT', '/dashboards', {
    name: d.name, grid_cols: grid?.cols ?? d.grid_cols, grid_rows: grid?.rows ?? d.grid_rows, layout: { ...(d.layout || {}), ...patch },
  });
}

export const isAdmin = (u: User) => u.role === 'admin' || u.role === 'super_admin';
export const canOperate = (u: User) => isAdmin(u) || u.role === 'operator';
export const canView =(u: User) => u.role !== 'auditor';
export const canAudit = (u: User) => isAdmin(u) || u.role === 'auditor';
