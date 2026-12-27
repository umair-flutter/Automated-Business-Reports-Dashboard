"use client";

import { useCallback, useEffect, useState } from "react";
import { useApp } from "@/components/AppContext";
import { NeedClient } from "@/components/Shell";
import { Empty, ErrorNote, StatusBadge } from "@/components/ui";
import { api, type Alert, type SyncRun } from "@/lib/api";
import { SOURCE_LABELS, pct, timeAgo } from "@/lib/format";

export default function AlertsPage() {
  return <NeedClient><Alerts /></NeedClient>;
}

function Alerts() {
  const { client, isAdmin } = useApp();
  const cid = client!.id;
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [runs, setRuns] = useState<SyncRun[]>([]);
  const [showAll, setShowAll] = useState(false);
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");

  const load = useCallback(async () => {
    const [a, r] = await Promise.all([
      api<Alert[]>(`/clients/${cid}/alerts?include_acknowledged=${showAll}`),
      api<SyncRun[]>(`/clients/${cid}/sync-runs?limit=40`),
    ]);
    setAlerts(a); setRuns(r);
  }, [cid, showAll]);

  useEffect(() => { load().catch((e) => setError(e.message)); }, [load]);

  async function ack(id: number) {
    await api(`/clients/${cid}/alerts/${id}/ack`, { method: "POST" });
    await load();
  }

  async function check() {
    setError(""); setMsg("");
    try {
      const r = await api<{ day: string; new_alerts: number }>(`/clients/${cid}/alerts/check`, { method: "POST", json: {} });
      setMsg(`Checked ${r.day}: ${r.new_alerts} new alert(s).`);
      await load();
    } catch (e) { setError((e as Error).message); }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="h1">Alerts</h1>
          <p className="text-sm text-slate-500">
            Any metric moving more than {client!.alert_threshold_pct}% vs its 7-day average, and any data source that fails to sync.
          </p>
        </div>
        <div className="flex items-center gap-3">
          <label className="flex items-center gap-2 text-sm text-slate-600">
            <input type="checkbox" checked={showAll} onChange={(e) => setShowAll(e.target.checked)} /> Show dismissed
          </label>
          {isAdmin && <button className="btn-ghost" onClick={check}>Run check now</button>}
        </div>
      </div>
      <ErrorNote error={error} />
      {msg && <p className="rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-700">{msg}</p>}

      {!alerts.length ? <Empty title="No open alerts">All metrics are within normal ranges.</Empty> : (
        <div className="card divide-y divide-slate-100">
          {alerts.map((a) => (
            <div key={a.id} className={`flex items-start gap-4 p-4 ${a.acknowledged ? "opacity-50" : ""}`}>
              <span className={`badge mt-0.5 shrink-0 ${a.kind === "connector_error" ? "bg-red-50 text-red-700" : (a.pct_change ?? 0) > 0 ? "bg-amber-50 text-amber-700" : "bg-orange-50 text-orange-700"}`}>
                {a.kind === "connector_error" ? "✕ Sync error" : `${(a.pct_change ?? 0) > 0 ? "▲" : "▼"} ${pct(a.pct_change)}`}
              </span>
              <div className="min-w-0 flex-1">
                <p className="text-sm">{a.message}</p>
                <p className="mt-0.5 text-xs text-slate-400">{a.date} · {SOURCE_LABELS[a.source] ?? a.source}</p>
              </div>
              {isAdmin && !a.acknowledged && <button className="text-xs text-slate-500 underline hover:text-slate-800" onClick={() => ack(a.id)}>Dismiss</button>}
            </div>
          ))}
        </div>
      )}

      <div className="card overflow-hidden">
        <div className="border-b border-slate-100 px-5 py-3 font-semibold">Sync log</div>
        <div className="max-h-96 overflow-auto">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-slate-50 text-xs text-slate-500">
              <tr>{["Source", "Day", "Trigger", "Status", "Rows", "Took", "When"].map((h) => <th key={h} className="px-4 py-2 text-left font-medium">{h}</th>)}</tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {runs.map((r) => (
                <tr key={r.id} title={r.error ?? ""}>
                  <td className="px-4 py-2">{SOURCE_LABELS[r.source] ?? r.source}</td>
                  <td className="px-4 py-2 tabular-nums">{r.date}</td>
                  <td className="px-4 py-2 text-slate-500">{r.trigger}</td>
                  <td className="px-4 py-2"><StatusBadge status={r.status} />{r.error && <div className="mt-1 max-w-xs truncate text-xs text-red-600">{r.error}</div>}</td>
                  <td className="px-4 py-2 tabular-nums">{r.rows}</td>
                  <td className="px-4 py-2 tabular-nums text-slate-500">{r.duration_ms}ms</td>
                  <td className="px-4 py-2 text-slate-500">{timeAgo(r.started_at)}</td>
                </tr>
              ))}
              {!runs.length && <tr><td colSpan={7} className="px-4 py-8 text-center text-slate-400">No syncs yet.</td></tr>}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
