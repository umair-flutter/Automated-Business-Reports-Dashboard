"use client";

import { useCallback, useEffect, useState } from "react";
import { useApp } from "@/components/AppContext";
import { NeedClient } from "@/components/Shell";
import { ErrorNote, StatusBadge } from "@/components/ui";
import { api, type Client, type Connection, type Goal } from "@/lib/api";
import { SOURCE_COLORS, fmt, timeAgo } from "@/lib/format";

export default function SettingsPage() {
  const { isAdmin } = useApp();
  if (!isAdmin) return <p className="text-sm text-slate-500">Only admins can change settings.</p>;
  return <NeedClient><Settings /></NeedClient>;
}

function Settings() {
  const { client } = useApp();
  return (
    <div className="space-y-8">
      <div>
        <h1 className="h1">{client!.name} — settings</h1>
        <p className="text-sm text-slate-500">Data sources, report delivery, alerts and goals for this client.</p>
      </div>
      <Connections />
      <ClientForm key={client!.id} />
      <Goals />
    </div>
  );
}

// ---------------------------------------------------------------- connections
function Connections() {
  const { client, reloadClients } = useApp();
  const cid = client!.id;
  const [conns, setConns] = useState<Connection[]>([]);
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const [syncing, setSyncing] = useState(false);

  const load = useCallback(async () => setConns(await api<Connection[]>(`/clients/${cid}/connections`)), [cid]);
  useEffect(() => { load().catch((e) => setError(e.message)); }, [load]);

  async function sync(days: number) {
    setSyncing(true); setError(""); setMsg("");
    try {
      await api(`/clients/${cid}/sync`, { method: "POST", json: { days } });
      setMsg(days > 3 ? `Backfilling ${days} days in the background — refresh in a minute.` : "Sync started — refresh in a few seconds.");
      setTimeout(() => { load(); reloadClients(); }, 4000);
    } catch (e) { setError((e as Error).message); } finally { setSyncing(false); }
  }

  const anyConnected = conns.some((c) => c.connected);
  return (
    <section className="space-y-3">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold">Data sources</h2>
          <p className="text-sm text-slate-500">Synced nightly at 2am {client!.timezone}, re-pulling the last 3 days so late ad conversions are captured.</p>
        </div>
        <div className="flex gap-2">
          <button className="btn-ghost" disabled={!anyConnected || syncing} onClick={() => sync(3)}>Sync now</button>
          <button className="btn-ghost" disabled={!anyConnected || syncing} onClick={() => sync(90)}>Backfill 90 days</button>
        </div>
      </div>
      <ErrorNote error={error} />
      {msg && <p className="rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-700">{msg}</p>}
      <div className="grid gap-4 lg:grid-cols-2">
        {conns.map((c) => <ConnectionCard key={c.source} cid={cid} conn={c} onChange={() => { load(); reloadClients(); }} />)}
      </div>
    </section>
  );
}

function ConnectionCard({ cid, conn, onChange }: { cid: number; conn: Connection; onChange: () => void }) {
  const [open, setOpen] = useState(false);
  const [config, setConfig] = useState<Record<string, string>>(conn.config);
  const [creds, setCreds] = useState<Record<string, string>>({});
  const [demo, setDemo] = useState(conn.demo_mode);
  const [enabled, setEnabled] = useState(conn.connected ? conn.enabled : true);
  const [busy, setBusy] = useState("");
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);

  async function save() {
    setBusy("save"); setResult(null);
    try {
      await api(`/clients/${cid}/connections/${conn.source}`, { method: "PUT", json: { config, credentials: creds, demo_mode: demo, enabled } });
      setCreds({});
      setResult({ ok: true, text: "Saved. Click Test, then Backfill to load history." });
      onChange();
    } catch (e) { setResult({ ok: false, text: (e as Error).message }); } finally { setBusy(""); }
  }

  async function test() {
    setBusy("test"); setResult(null);
    try {
      const r = await api<{ ok: boolean; error?: string; date?: string; metrics?: { metric: string; value: number }[] }>(
        `/clients/${cid}/connections/${conn.source}/test`, { method: "POST" });
      setResult(r.ok
        ? { ok: true, text: `Connected ✓  ${r.date}: ` + (r.metrics ?? []).map((m) => `${m.metric}=${fmt(m.value, "number")}`).join(", ") }
        : { ok: false, text: r.error ?? "Failed" });
    } catch (e) { setResult({ ok: false, text: (e as Error).message }); } finally { setBusy(""); }
  }

  async function remove() {
    if (!confirm(`Disconnect ${conn.label}? Historical data is kept.`)) return;
    await api(`/clients/${cid}/connections/${conn.source}`, { method: "DELETE" });
    onChange();
  }

  return (
    <div className="card p-5">
      <div className="flex items-center gap-3">
        <span className="h-3 w-3 rounded-full" style={{ background: SOURCE_COLORS[conn.source] }} />
        <div className="flex-1">
          <div className="font-medium">{conn.label}</div>
          <div className="text-xs text-slate-500">
            {conn.connected ? <>Last sync {timeAgo(conn.last_synced_at)}{conn.demo_mode && " · demo data"}</> : conn.metrics.join(", ")}
          </div>
        </div>
        <StatusBadge status={conn.connected ? conn.status : "not_connected"} />
        <button className="btn-ghost px-2.5 py-1.5 text-xs" onClick={() => setOpen(!open)}>{open ? "Close" : conn.connected ? "Edit" : "Connect"}</button>
      </div>
      {conn.last_error && <p className="mt-3 rounded bg-red-50 px-2 py-1.5 text-xs text-red-700">{conn.last_error}</p>}
      {open && (
        <div className="mt-4 space-y-3 border-t border-slate-100 pt-4">
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={demo} onChange={(e) => setDemo(e.target.checked)} />
            Use demo data (no credentials needed)
          </label>
          {!demo && conn.fields.map((f) => {
            const isCfg = f.where === "config";
            const isSet = conn.credentials_set.includes(f.key);
            const value = isCfg ? config[f.key] ?? "" : creds[f.key] ?? "";
            const set = (v: string) => (isCfg ? setConfig({ ...config, [f.key]: v }) : setCreds({ ...creds, [f.key]: v }));
            const ph = !isCfg && isSet ? "•••••• saved — leave blank to keep" : f.optional ? "optional" : "";
            return (
              <div key={f.key}>
                <label className="label">{f.label}</label>
                {f.multiline
                  ? <textarea className="input h-24 font-mono text-xs" placeholder={ph} value={value} onChange={(e) => set(e.target.value)} />
                  : <input className="input" type={f.secret ? "password" : "text"} autoComplete="off" placeholder={ph} value={value} onChange={(e) => set(e.target.value)} />}
              </div>
            );
          })}
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} /> Include in nightly sync
          </label>
          {result && <p className={`rounded px-2 py-1.5 text-xs ${result.ok ? "bg-emerald-50 text-emerald-700" : "bg-red-50 text-red-700"}`}>{result.text}</p>}
          <div className="flex flex-wrap gap-2">
            <button className="btn-primary" disabled={!!busy} onClick={save}>{busy === "save" ? "Saving…" : "Save"}</button>
            {conn.connected && <button className="btn-ghost" disabled={!!busy} onClick={test}>{busy === "test" ? "Testing…" : "Test connection"}</button>}
            {conn.connected && <button className="btn-danger ml-auto" onClick={remove}>Disconnect</button>}
          </div>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- client settings
const TIMEZONES = typeof Intl.supportedValuesOf === "function" ? Intl.supportedValuesOf("timeZone") : ["UTC"];

function ClientForm() {
  const { client, reloadClients } = useApp();
  const c = client!;
  const [form, setForm] = useState({
    name: c.name, timezone: c.timezone, currency: c.currency,
    report_emails: c.report_emails.join(", "), alert_emails: c.alert_emails.join(", "),
    alert_threshold_pct: c.alert_threshold_pct, alerts_enabled: c.alerts_enabled,
    weekly_report_enabled: c.weekly_report_enabled, slack_digest_enabled: c.slack_digest_enabled, slack_webhook_url: "",
  });
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const list = (s: string) => s.split(/[,\s]+/).map((x) => x.trim()).filter(Boolean);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setMsg(""); setError("");
    try {
      const body: Record<string, unknown> = { ...form, report_emails: list(form.report_emails), alert_emails: list(form.alert_emails) };
      if (!form.slack_webhook_url) delete body.slack_webhook_url;
      await api<Client>(`/clients/${c.id}`, { method: "PATCH", json: body });
      await reloadClients();
      setMsg("Saved.");
    } catch (err) { setError((err as Error).message); }
  }
  const tz = TIMEZONES.includes("UTC") ? TIMEZONES : ["UTC", ...TIMEZONES];

  return (
    <section className="card p-6">
      <h2 className="mb-4 text-lg font-semibold">Reports & alerts</h2>
      <form onSubmit={save} className="grid gap-4 md:grid-cols-2">
        <div><label className="label">Client name</label><input className="input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
        <div className="grid grid-cols-2 gap-3">
          <div><label className="label">Timezone</label>
            <select className="input" value={form.timezone} onChange={(e) => setForm({ ...form, timezone: e.target.value })}>
              {tz.map((t) => <option key={t}>{t}</option>)}
            </select></div>
          <div><label className="label">Currency</label><input className="input uppercase" maxLength={3} value={form.currency} onChange={(e) => setForm({ ...form, currency: e.target.value.toUpperCase() })} /></div>
        </div>
        <div><label className="label">Weekly report recipients (comma separated)</label><input className="input" value={form.report_emails} onChange={(e) => setForm({ ...form, report_emails: e.target.value })} /></div>
        <div><label className="label">Alert recipients (defaults to report recipients)</label><input className="input" value={form.alert_emails} onChange={(e) => setForm({ ...form, alert_emails: e.target.value })} /></div>
        <div><label className="label">Alert when a metric moves more than (%) vs 7-day average</label>
          <input className="input" type="number" min={1} max={1000} value={form.alert_threshold_pct} onChange={(e) => setForm({ ...form, alert_threshold_pct: Number(e.target.value) })} /></div>
        <div><label className="label">Slack incoming webhook {c.slack_webhook_set && "(saved — leave blank to keep)"}</label>
          <input className="input" type="password" placeholder="https://hooks.slack.com/services/…" value={form.slack_webhook_url} onChange={(e) => setForm({ ...form, slack_webhook_url: e.target.value })} /></div>
        <div className="flex flex-wrap gap-5 text-sm md:col-span-2">
          {([["weekly_report_enabled", "Email weekly report (Mon 8am)"], ["alerts_enabled", "Anomaly & sync-failure alerts"], ["slack_digest_enabled", "Slack daily digest"]] as const).map(([k, l]) => (
            <label key={k} className="flex items-center gap-2"><input type="checkbox" checked={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.checked })} />{l}</label>
          ))}
        </div>
        <div className="flex items-center gap-3 md:col-span-2">
          <button className="btn-primary">Save settings</button>
          {msg && <span className="text-sm text-emerald-600">{msg}</span>}
          <ErrorNote error={error} />
        </div>
      </form>
    </section>
  );
}

// ---------------------------------------------------------------- goals
function Goals() {
  const { client } = useApp();
  const cid = client!.id;
  const [goals, setGoals] = useState<Goal[]>([]);
  const [kpis, setKpis] = useState<{ key: string; label: string; higher_is_better: boolean }[]>([]);
  const [form, setForm] = useState({ metric: "revenue", target: "", period: "month", direction: "above" });
  const [error, setError] = useState("");

  const load = useCallback(async () => setGoals(await api<Goal[]>(`/clients/${cid}/goals`)), [cid]);
  useEffect(() => {
    load();
    api<typeof kpis>("/meta/kpis").then(setKpis);
  }, [load]);

  async function add(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await api(`/clients/${cid}/goals`, { method: "POST", json: { ...form, target: Number(form.target) } });
      setForm({ ...form, target: "" });
      await load();
    } catch (err) { setError((err as Error).message); }
  }

  return (
    <section id="goals" className="card p-6">
      <h2 className="mb-1 text-lg font-semibold">Goals</h2>
      <p className="mb-4 text-sm text-slate-500">Shown on the dashboard and in the Slack digest, with an end-of-period projection.</p>
      <form onSubmit={add} className="mb-5 flex flex-wrap items-end gap-2">
        <div><label className="label">Metric</label>
          <select className="input" value={form.metric} onChange={(e) => {
            const k = kpis.find((x) => x.key === e.target.value);
            setForm({ ...form, metric: e.target.value, direction: k && !k.higher_is_better ? "below" : "above" });
          }}>{kpis.map((k) => <option key={k.key} value={k.key}>{k.label}</option>)}</select></div>
        <div><label className="label">Keep it</label>
          <select className="input" value={form.direction} onChange={(e) => setForm({ ...form, direction: e.target.value })}>
            <option value="above">at or above</option><option value="below">at or below</option></select></div>
        <div><label className="label">Target</label><input className="input w-32" type="number" step="any" min="0" required value={form.target} onChange={(e) => setForm({ ...form, target: e.target.value })} /></div>
        <div><label className="label">Per</label>
          <select className="input" value={form.period} onChange={(e) => setForm({ ...form, period: e.target.value })}>
            <option value="week">week</option><option value="month">month</option><option value="quarter">quarter</option></select></div>
        <button className="btn-primary">Add goal</button>
      </form>
      <ErrorNote error={error} />
      <ul className="divide-y divide-slate-100">
        {goals.map((g) => (
          <li key={g.id} className="flex items-center gap-3 py-2.5 text-sm">
            <span className="flex-1">{g.label} {g.direction === "below" ? "≤" : "≥"} <b>{fmt(g.target, g.format, client!.currency)}</b> per {g.period}</span>
            <span className="text-slate-500">{fmt(g.actual, g.format, client!.currency)} so far</span>
            <StatusBadge status={g.status} />
            <button className="text-xs text-red-600 underline" onClick={async () => { await api(`/clients/${cid}/goals/${g.id}`, { method: "DELETE" }); load(); }}>Remove</button>
          </li>
        ))}
        {!goals.length && <li className="py-2 text-sm text-slate-400">No goals yet.</li>}
      </ul>
    </section>
  );
}
