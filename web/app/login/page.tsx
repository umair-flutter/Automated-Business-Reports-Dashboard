"use client";

import Link from "next/link";
import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { api, auth, type PublicInfo, type User } from "@/lib/api";

type Mode = "login" | "signup" | "forgot";

const DEMO_ACCOUNTS = [
  { email: "admin@demo.agency", label: "Agency admin", hint: "All clients, settings, team" },
  { email: "client@acme.example", label: "Client login", hint: "One client, read-only" },
];

export default function LoginPage() {
  return <Suspense><Login /></Suspense>;
}

function Login() {
  const router = useRouter();
  const params = useSearchParams();
  const [mode, setMode] = useState<Mode>(() => (params.get("mode") === "signup" ? "signup" : "login"));
  const [form, setForm] = useState({ email: "", password: "", organization: "", name: "" });
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState("");
  const [info, setInfo] = useState<PublicInfo | null>(null);

  useEffect(() => {
    api<PublicInfo>("/meta/public").then(setInfo).catch(() => setInfo(null));
  }, []);

  function landing(user: User, signup: boolean) {
    if (signup) return "/agency";
    return user.role === "admin" ? "/overview" : "/dashboard";
  }

  async function signIn(email: string, password: string, signup = false) {
    const res = await api<{ token: string; user: User }>(signup ? "/auth/signup" : "/auth/login", {
      method: "POST",
      json: signup ? form : { email, password },
    });
    auth.set(res.token);
    router.push(landing(res.user, signup));
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy("form"); setError(""); setNotice("");
    try {
      if (mode === "forgot") {
        const r = await api<{ message: string }>("/auth/forgot-password", { method: "POST", json: { email: form.email } });
        setNotice(r.message);
      } else {
        await signIn(form.email, form.password, mode === "signup");
      }
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy("");
    }
  }

  async function demo(email: string) {
    setBusy(email); setError("");
    try { await signIn(email, "demo12345"); } catch (err) { setError((err as Error).message); setBusy(""); }
  }

  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [k]: e.target.value });
  const go = (m: Mode) => { setMode(m); setError(""); setNotice(""); };
  const title = { login: "Sign in", signup: "Create your workspace", forgot: "Reset your password" }[mode];
  const subtitle = {
    login: "Your business numbers, in one place.",
    signup: "Free to start. Add clients after signing up.",
    forgot: "Enter your email and we'll send you a reset link.",
  }[mode];

  return (
    <main className="flex min-h-screen items-center justify-center bg-gradient-to-br from-indigo-50 via-white to-slate-100 p-4">
      <div className="w-full max-w-sm">
        <Link href="/" className="mb-4 inline-block text-sm text-slate-500 hover:text-slate-800">← Back to home</Link>
        <div className="card p-7">
          <div className="mb-6">
            <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-lg bg-brand text-lg font-bold text-white">R</div>
            <h1 className="h1">{title}</h1>
            <p className="mt-1 text-sm text-slate-500">{subtitle}</p>
          </div>

          {mode === "login" && info?.demo && (
            <div className="mb-6 rounded-lg border border-indigo-100 bg-indigo-50/60 p-3">
              <p className="mb-2 text-xs font-medium text-indigo-900">Try the live demo — one click, no sign-up</p>
              <div className="grid grid-cols-2 gap-2">
                {DEMO_ACCOUNTS.map((d) => (
                  <button key={d.email} type="button" disabled={!!busy} onClick={() => demo(d.email)}
                    className="rounded-lg border border-indigo-200 bg-white px-2.5 py-2 text-left transition hover:border-indigo-400 disabled:opacity-50">
                    <span className="block text-sm font-medium text-slate-800">{busy === d.email ? "Signing in…" : d.label}</span>
                    <span className="block text-[11px] leading-tight text-slate-500">{d.hint}</span>
                  </button>
                ))}
              </div>
            </div>
          )}

          <form onSubmit={submit} className="space-y-4">
            {mode === "signup" && (
              <>
                <div>
                  <label className="label" htmlFor="organization">Company / agency name</label>
                  <input id="organization" className="input" required minLength={2} value={form.organization} onChange={set("organization")} />
                </div>
                <div>
                  <label className="label" htmlFor="name">Your name</label>
                  <input id="name" className="input" value={form.name} onChange={set("name")} />
                </div>
              </>
            )}
            <div>
              <label className="label" htmlFor="email">Email</label>
              <input id="email" className="input" type="email" required autoComplete="email" value={form.email} onChange={set("email")} />
            </div>
            {mode !== "forgot" && (
              <div>
                <div className="flex items-center justify-between">
                  <label className="label" htmlFor="password">Password</label>
                  {mode === "login" && <button type="button" className="mb-1 text-xs text-brand" onClick={() => go("forgot")}>Forgot password?</button>}
                </div>
                <input id="password" className="input" type="password" required minLength={mode === "signup" ? 8 : 1}
                  autoComplete={mode === "login" ? "current-password" : "new-password"} value={form.password} onChange={set("password")} />
                {mode === "signup" && <p className="mt-1 text-xs text-slate-400">At least 8 characters.</p>}
              </div>
            )}
            {error && <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
            {notice && <p role="status" className="rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-700">{notice}</p>}
            <button className="btn-primary w-full" disabled={!!busy}>
              {busy === "form" ? "Please wait…" : mode === "login" ? "Sign in" : mode === "signup" ? "Create account" : "Send reset link"}
            </button>
          </form>
          <p className="mt-5 text-center text-sm text-slate-500">
            {mode === "login" ? "New here? " : mode === "signup" ? "Already have an account? " : "Remembered it? "}
            <button className="font-medium text-brand" onClick={() => go(mode === "login" ? "signup" : "login")}>
              {mode === "login" ? "Create an account" : "Sign in"}
            </button>
          </p>
        </div>
      </div>
    </main>
  );
}
