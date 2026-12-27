"use client";

import { useCallback, useEffect, useState } from "react";
import { useApp } from "@/components/AppContext";
import { ErrorNote } from "@/components/ui";
import { api, type Client, type TeamUser } from "@/lib/api";
import { SOURCE_LABELS, timeAgo } from "@/lib/format";


export default function AgencyPage() {
  const { isAdmin } = useApp();
  if (!isAdmin) return <p className="text-sm text-slate-500">Only admins can manage the agency.</p>;
  return (
    <div className="space-y-8">
      <div>
        <h1 className="h1">Agency & team</h1>
        <p className="text-sm text-slate-500">Clients, white-label branding (used on the dashboard, emails and PDFs) and logins.</p>
      </div>
      <ClientsSection />
      <ArchivedSection />
      <BrandingSection />
      <TeamSection />
    </div>
  );
}

function ClientsSection() {
  const { clients, reloadClients, setClientId } = useApp();
  const [form, setForm] = useState({ name: "", timezone: Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC", currency: "USD", report_emails: "" });
  const [error, setError] = useState("");

  async function create(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    try {
      const c = await api<Client>("/clients", {
        method: "POST",
        json: { ...form, report_emails: form.report_emails.split(/[,\s]+/).filter(Boolean) },
      });
      await reloadClients();
      setClientId(c.id);
      window.location.href = "/settings";
    } catch (err) { setError((err as Error).message); }
  }

  async function archive(c: Client) {
    if (!confirm(`Archive ${c.name}? Its data is kept but it disappears from the dashboard and stops syncing.`)) return;
    await api(`/clients/${c.id}`, { method: "DELETE" });
    await reloadClients();
    window.dispatchEvent(new Event("clients-archived"));
  }

  return (
    <section className="card p-6">
      <h2 className="mb-4 text-lg font-semibold">Clients ({clients.length})</h2>
      <div className="mb-6 overflow-auto">
        <table className="w-full text-sm">
          <thead className="text-xs text-slate-500"><tr>
            <th className="py-2 text-left font-medium">Client</th><th className="py-2 text-left font-medium">Sources</th>
            <th className="py-2 text-left font-medium">Last sync</th><th className="py-2 text-left font-medium">Report to</th><th /></tr></thead>
          <tbody className="divide-y divide-slate-100">
            {clients.map((c) => {
              const last = c.connections.map((x) => x.last_synced_at).filter(Boolean).sort().pop() ?? null;
              const failing = c.connections.filter((x) => x.status === "error");
              return (
                <tr key={c.id}>
                  <td className="py-2.5 font-medium">{c.name}<div className="text-xs font-normal text-slate-400">{c.timezone} · {c.currency}</div></td>
                  <td className="py-2.5">{c.connections.map((x) => SOURCE_LABELS[x.source]).join(", ") || <span className="text-slate-400">none</span>}
                    {failing.length > 0 && <div className="text-xs text-red-600">⚠ {failing.map((x) => SOURCE_LABELS[x.source]).join(", ")} failing</div>}</td>
                  <td className="py-2.5 text-slate-500">{timeAgo(last)}</td>
                  <td className="py-2.5 text-slate-500">{c.report_emails.join(", ") || "—"}</td>
                  <td className="py-2.5 text-right">
                    <button className="mr-3 text-xs text-brand underline" onClick={() => { setClientId(c.id); window.location.href = "/dashboard"; }}>Open</button>
                    <button className="text-xs text-slate-500 underline" onClick={() => archive(c)}>Archive</button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <h3 className="mb-2 text-sm font-semibold">Add a client</h3>
      <form onSubmit={create} className="flex flex-wrap items-end gap-2">
        <div><label className="label">Name</label><input className="input" required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
        <div><label className="label">Timezone</label><input className="input w-44" value={form.timezone} onChange={(e) => setForm({ ...form, timezone: e.target.value })} /></div>
        <div><label className="label">Currency</label><input className="input w-20 uppercase" maxLength={3} value={form.currency} onChange={(e) => setForm({ ...form, currency: e.target.value.toUpperCase() })} /></div>
        <div className="min-w-[220px] flex-1"><label className="label">Report emails</label><input className="input" value={form.report_emails} onChange={(e) => setForm({ ...form, report_emails: e.target.value })} /></div>
        <button className="btn-primary">Create & connect sources</button>
      </form>
      <div className="mt-2"><ErrorNote error={error} /></div>
    </section>
  );
}

function ArchivedSection() {
  const { reloadClients } = useApp();
  const [list, setList] = useState<Client[]>([]);
  const load = useCallback(async () => setList(await api<Client[]>("/clients/archived")), []);
  useEffect(() => {
    load();
    const h = () => { load(); };
    window.addEventListener("clients-archived", h);
    return () => window.removeEventListener("clients-archived", h);
  }, [load]);
  if (!list.length) return null;
  return (
    <section className="card p-6">
      <h2 className="mb-1 text-lg font-semibold">Archived clients ({list.length})</h2>
      <p className="mb-3 text-sm text-slate-500">History is kept. Restoring brings the client back and resumes nightly syncs.</p>
      <ul className="divide-y divide-slate-100">
        {list.map((c) => (
          <li key={c.id} className="flex items-center gap-3 py-2 text-sm">
            <span className="flex-1">{c.name} <span className="text-slate-400">{c.timezone} · {c.currency}</span></span>
            <button className="btn-ghost px-2.5 py-1.5 text-xs" onClick={async () => {
              await api(`/clients/${c.id}/restore`, { method: "POST" });
              await Promise.all([load(), reloadClients()]);
            }}>Restore</button>
          </li>
        ))}
      </ul>
    </section>
  );
}

function BrandingSection() {
  const { user, reloadUser } = useApp();
  const org = user.organization;
  const [form, setForm] = useState({ name: org.name, logo_url: org.logo_url ?? "", brand_color: org.brand_color, report_footer: org.report_footer ?? "" });
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setMsg(""); setError("");
    try {
      await api("/org", { method: "PATCH", json: { ...form, logo_url: form.logo_url || null, report_footer: form.report_footer || null } });
      await reloadUser();
      setMsg("Branding saved.");
    } catch (err) { setError((err as Error).message); }
  }

  return (
    <section className="card p-6">
      <h2 className="mb-1 text-lg font-semibold">White-label branding</h2>
      <p className="mb-4 text-sm text-slate-500">Your clients see this name, logo and colour — never ours.</p>
      <form onSubmit={save} className="grid gap-4 md:grid-cols-2">
        <div><label className="label">Agency name</label><input className="input" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
        <div><label className="label">Logo URL (PNG/JPG, public https)</label><input className="input" placeholder="https://…/logo.png" value={form.logo_url} onChange={(e) => setForm({ ...form, logo_url: e.target.value })} /></div>
        <div><label className="label">Brand colour</label>
          <div className="flex gap-2"><input type="color" className="h-9 w-12 rounded border border-slate-300" value={form.brand_color} onChange={(e) => setForm({ ...form, brand_color: e.target.value })} />
            <input className="input" value={form.brand_color} onChange={(e) => setForm({ ...form, brand_color: e.target.value })} /></div></div>
        <div><label className="label">Report footer</label><input className="input" placeholder="Prepared by Acme Agency · acme.agency" value={form.report_footer} onChange={(e) => setForm({ ...form, report_footer: e.target.value })} /></div>
        <div className="flex items-center gap-3 md:col-span-2">
          <button className="btn-primary">Save branding</button>
          {msg && <span className="text-sm text-emerald-600">{msg}</span>}
          <ErrorNote error={error} />
        </div>
      </form>
    </section>
  );
}

function TeamSection() {
  const { clients, user } = useApp();
  const [users, setUsers] = useState<TeamUser[]>([]);
  const [form, setForm] = useState({ email: "", name: "", password: "", role: "viewer", client_id: "" });
  const [error, setError] = useState("");

  const [msg, setMsg] = useState("");
  const load = useCallback(async () => setUsers(await api<TeamUser[]>("/org/users")), []);
  useEffect(() => { load(); }, [load]);

  async function patch(u: TeamUser, body: Record<string, unknown>, done?: string) {
    setError(""); setMsg("");
    try {
      await api(`/org/users/${u.id}`, { method: "PATCH", json: body });
      setMsg(done ?? `${u.email} ${body.is_active === false ? "deactivated" : "updated"}.`);
      await load();
    } catch (err) { setError((err as Error).message); }
  }

  function resetPw(u: TeamUser) {
    const pw = prompt(`New temporary password for ${u.email} (8+ characters). Share it with them securely.`);
    if (pw === null) return;
    if (pw.length < 8) { setError("Password must be at least 8 characters"); return; }
    patch(u, { password: pw }, `Password reset for ${u.email}.`);
  }

  async function add(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    try {
      await api("/org/users", { method: "POST", json: { ...form, client_id: form.role === "viewer" ? Number(form.client_id) || null : null } });
      setForm({ email: "", name: "", password: "", role: "viewer", client_id: "" });
      setMsg("Login created. Share the email and temporary password with them — they can change it under Your account.");
      await load();
    } catch (err) { setError((err as Error).message); }
  }

  return (
    <section className="card p-6">
      <h2 className="mb-1 text-lg font-semibold">Logins</h2>
      <p className="mb-4 text-sm text-slate-500">Admins manage everything. Client logins see only their own dashboard, reports and alerts (read-only).</p>
      <ul className="mb-5 divide-y divide-slate-100">
        {users.map((u) => (
          <li key={u.id} className={`flex flex-wrap items-center gap-3 py-2.5 text-sm ${u.is_active ? "" : "opacity-60"}`}>
            <span className="min-w-[200px] flex-1">{u.name || u.email} <span className="text-slate-400">{u.email}</span></span>
            <span className="badge bg-slate-100 text-slate-600">{u.role === "admin" ? "Admin" : `Client: ${clients.find((c) => c.id === u.client_id)?.name ?? "archived client"}`}</span>
            {!u.is_active && <span className="badge bg-red-50 text-red-700">Deactivated</span>}
            {u.id === user.id ? <span className="text-xs text-slate-400">You</span> : (
              <span className="flex gap-3">
                <button className="text-xs text-slate-600 underline" onClick={() => resetPw(u)}>Reset password</button>
                <button className="text-xs text-slate-600 underline" onClick={() => patch(u, { is_active: !u.is_active })}>
                  {u.is_active ? "Deactivate" : "Reactivate"}</button>
                <button className="text-xs text-red-600 underline" onClick={async () => {
                  if (confirm(`Remove ${u.email}? This cannot be undone.`)) { await api(`/org/users/${u.id}`, { method: "DELETE" }); load(); }
                }}>Remove</button>
              </span>
            )}
          </li>
        ))}
      </ul>
      {msg && <p role="status" className="mb-3 rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-700">{msg}</p>}
      <form onSubmit={add} className="flex flex-wrap items-end gap-2">
        <div><label className="label">Email</label><input className="input" type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></div>
        <div><label className="label">Name</label><input className="input w-36" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></div>
        <div><label className="label">Temporary password</label><input className="input w-40" type="password" minLength={8} required autoComplete="new-password" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /></div>
        <div><label className="label">Role</label>
          <select className="input" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>
            <option value="viewer">Client login</option><option value="admin">Admin</option></select></div>
        {form.role === "viewer" && (
          <div><label className="label">Client</label>
            <select className="input" required value={form.client_id} onChange={(e) => setForm({ ...form, client_id: e.target.value })}>
              <option value="">Choose…</option>{clients.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></div>
        )}
        <button className="btn-primary">Add login</button>
      </form>
      <div className="mt-2"><ErrorNote error={error} /></div>
    </section>
  );
}
