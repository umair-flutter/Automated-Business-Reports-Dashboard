"use client";

import { useState } from "react";
import { useApp } from "@/components/AppContext";
import { ErrorNote } from "@/components/ui";
import { api, auth } from "@/lib/api";

export default function AccountPage() {
  const { user, clients } = useApp();
  const ownClient = clients.find((c) => c.id === user.client_id);
  return (
    <div className="max-w-2xl space-y-6">
      <div>
        <h1 className="h1">Your account</h1>
        <p className="text-sm text-slate-500">
          {user.role === "admin"
            ? `Admin of ${user.organization.name}`
            : `Client login for ${ownClient?.name ?? "your business"}, provided by ${user.organization.name}`}
        </p>
      </div>
      <Profile />
      <Password />
      <button className="btn-ghost" onClick={() => { auth.clear(); localStorage.removeItem("abr_client"); window.location.href = "/login"; }}>
        Sign out
      </button>
    </div>
  );
}

function Profile() {
  const { user, reloadUser } = useApp();
  const [name, setName] = useState(user.name ?? "");
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setMsg(""); setError("");
    try {
      await api("/auth/me", { method: "PATCH", json: { name } });
      await reloadUser();
      setMsg("Profile saved.");
    } catch (err) { setError((err as Error).message); }
  }

  return (
    <section className="card p-6">
      <h2 className="mb-4 text-lg font-semibold">Profile</h2>
      <form onSubmit={save} className="space-y-4">
        <div>
          <label className="label" htmlFor="acc-email">Email</label>
          <input id="acc-email" className="input bg-slate-50 text-slate-500" value={user.email} disabled />
        </div>
        <div>
          <label className="label" htmlFor="acc-name">Name</label>
          <input id="acc-name" className="input" value={name} maxLength={200} onChange={(e) => setName(e.target.value)} />
        </div>
        <div className="flex items-center gap-3">
          <button className="btn-primary">Save profile</button>
          {msg && <span role="status" className="text-sm text-emerald-600">{msg}</span>}
          <ErrorNote error={error} />
        </div>
      </form>
    </section>
  );
}

function Password() {
  const [form, setForm] = useState({ current: "", next: "", repeat: "" });
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setMsg(""); setError("");
    if (form.next !== form.repeat) { setError("The new passwords don't match"); return; }
    setBusy(true);
    try {
      await api("/auth/password", { method: "POST", json: { current_password: form.current, new_password: form.next } });
      setForm({ current: "", next: "", repeat: "" });
      setMsg("Password changed.");
    } catch (err) { setError((err as Error).message); } finally { setBusy(false); }
  }

  const field = (k: keyof typeof form, label: string, auto: string) => (
    <div>
      <label className="label" htmlFor={`pw-${k}`}>{label}</label>
      <input id={`pw-${k}`} className="input" type="password" required minLength={k === "current" ? 1 : 8} autoComplete={auto}
        value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })} />
    </div>
  );

  return (
    <section className="card p-6">
      <h2 className="mb-4 text-lg font-semibold">Change password</h2>
      <form onSubmit={save} className="space-y-4">
        {field("current", "Current password", "current-password")}
        <div className="grid gap-4 sm:grid-cols-2">
          {field("next", "New password (8+ characters)", "new-password")}
          {field("repeat", "Repeat new password", "new-password")}
        </div>
        <div className="flex items-center gap-3">
          <button className="btn-primary" disabled={busy}>{busy ? "Saving…" : "Change password"}</button>
          {msg && <span role="status" className="text-sm text-emerald-600">{msg}</span>}
          <ErrorNote error={error} />
        </div>
      </form>
    </section>
  );
}
