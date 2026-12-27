// Tiny typed fetch wrapper. All calls go to /api on the same origin (proxied to FastAPI).

export type Org = { id: number; name: string; logo_url: string | null; brand_color: string; report_footer: string | null };
export type User = { id: number; email: string; name: string | null; role: "admin" | "viewer"; client_id: number | null; organization: Org };
export type ConnSummary = { source: string; status: string; demo_mode: boolean; enabled: boolean; last_synced_at: string | null };
export type Client = {
  id: number; name: string; timezone: string; currency: string;
  report_emails: string[]; alert_emails: string[]; alert_threshold_pct: number;
  alerts_enabled: boolean; weekly_report_enabled: boolean; slack_digest_enabled: boolean; slack_webhook_set: boolean;
  connections: ConnSummary[]; data_range?: { first: string | null; last: string | null };
};
export type Kpi = {
  key: string; label: string; format: Fmt; higher_is_better: boolean;
  value: number | null; previous: number | null; pct_change: number | null;
};
export type Fmt = "currency" | "number" | "percent" | "ratio";
export type Summary = { period: { start: string; end: string }; previous_period: { start: string; end: string }; kpis: Kpi[]; currency: string };
export type Point = { date: string } & Record<string, number | null | string>;
export type FactRow = { key: string; label: string; this_week: string; last_week: string; change: string; direction: string; good?: boolean | null };
export type Report = {
  id: number; period_start: string; period_end: string; bullets: string[]; generated_by: string;
  emailed_at: string | null; created_at: string; validation_notes: string | null;
  facts?: { kpis: FactRow[]; by_source: { source: string; label: string; kpis: FactRow[] }[]; drivers: string[] };
};
export type Alert = {
  id: number; kind: string; date: string; source: string; metric: string; value: number | null;
  baseline: number | null; pct_change: number | null; message: string; acknowledged: boolean; created_at: string;
};
export type Goal = {
  id: number; metric: string; label: string; format: Fmt; period: string; direction: string; target: number;
  actual: number | null; projected: number | null; pct_of_target: number | null; days_elapsed: number; days_total: number; status: string;
};
export type ConnField = { key: string; label: string; secret: boolean; where: "config" | "credentials"; multiline?: boolean; optional?: boolean };
export type Connection = {
  source: string; label: string; fields: ConnField[]; metrics: string[]; connected: boolean; config: Record<string, string>;
  credentials_set: string[]; demo_mode: boolean; enabled: boolean; status: string; last_error: string | null; last_synced_at: string | null;
};
export type SyncRun = { id: number; source: string; date: string; trigger: string; status: string; rows: number; error: string | null; duration_ms: number; started_at: string };
export type AskResult = { question: string; sql: string; columns: string[]; rows: unknown[][]; answer: string };

const TOKEN_KEY = "abr_token";

export const auth = {
  get token() {
    return typeof window === "undefined" ? null : localStorage.getItem(TOKEN_KEY);
  },
  set(token: string) {
    localStorage.setItem(TOKEN_KEY, token);
  },
  clear() {
    localStorage.removeItem(TOKEN_KEY);
  },
};

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T = unknown>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const headers: Record<string, string> = { ...(init.headers as Record<string, string>) };
  if (auth.token) headers.Authorization = `Bearer ${auth.token}`;
  let body = init.body;
  if (init.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(init.json);
  }
  const res = await fetch(`/api${path}`, { ...init, headers, body });
  if (res.status === 401 && typeof window !== "undefined" && auth.token && !/^\/auth\/(login|signup|forgot-password|reset-password)/.test(path)) {
    auth.clear();
    window.location.href = "/login";
  }
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const j = await res.json();
      msg = typeof j.detail === "string" ? j.detail : Array.isArray(j.detail) ? j.detail.map((d: { msg: string }) => d.msg).join(", ") : msg;
    } catch {}
    throw new ApiError(res.status, msg);
  }
  const ct = res.headers.get("content-type") || "";
  return (ct.includes("application/json") ? res.json() : res.text()) as Promise<T>;
}

/** Download an authenticated file (PDF/CSV) via blob. */
export async function download(path: string, filename: string, open = false) {
  const res = await fetch(`/api${path}`, { headers: auth.token ? { Authorization: `Bearer ${auth.token}` } : {} });
  if (!res.ok) throw new ApiError(res.status, "Download failed");
  const url = URL.createObjectURL(await res.blob());
  if (open) {
    window.open(url, "_blank");
  } else {
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    a.click();
  }
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

export type TeamUser = { id: number; email: string; name: string | null; role: "admin" | "viewer"; client_id: number | null; is_active: boolean; created_at: string };
export type OverviewKpi = { key: string; label: string; format: Fmt; higher_is_better: boolean };
export type OverviewRow = {
  id: number; name: string; currency: string; timezone: string; period: { start: string; end: string };
  kpis: Record<string, { value: number | null; pct_change: number | null }>;
  open_alerts: number; failing_sources: string[]; sources: string[]; last_synced_at: string | null; health: "ok" | "error" | "setup";
};
export type Overview = { days: number; clients: OverviewRow[]; kpis: OverviewKpi[] };
export type PublicInfo = { demo: boolean; ai: boolean };
