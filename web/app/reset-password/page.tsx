"use client";

import Link from "next/link";
import { Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { api, auth, type User } from "@/lib/api";

export default function ResetPasswordPage() {
  return <Suspense><Reset /></Suspense>;
}

function Reset() {
  const router = useRouter();
  const token = useSearchParams().get("token") ?? "";
  const [pw, setPw] = useState("");
  const [pw2, setPw2] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    if (pw !== pw2) { setError("The two passwords don't match"); return; }
    setBusy(true);
    try {
      const res = await api<{ token: string; user: User }>("/auth/reset-password", { method: "POST", json: { token, new_password: pw } });
      auth.set(res.token);
      router.push(res.user.role === "admin" ? "/overview" : "/dashboard");
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-gradient-to-br from-indigo-50 via-white to-slate-100 p-4">
      <div className="card w-full max-w-sm p-7">
        <h1 className="h1 mb-1">Choose a new password</h1>
        {!token ? (
          <p className="mt-3 text-sm text-slate-500">This link is missing its token. <Link className="text-brand underline" href="/login">Request a new reset link</Link>.</p>
        ) : (
          <form onSubmit={submit} className="mt-5 space-y-4">
            <div>
              <label className="label" htmlFor="pw">New password</label>
              <input id="pw" className="input" type="password" required minLength={8} autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} />
            </div>
            <div>
              <label className="label" htmlFor="pw2">Repeat new password</label>
              <input id="pw2" className="input" type="password" required minLength={8} autoComplete="new-password" value={pw2} onChange={(e) => setPw2(e.target.value)} />
            </div>
            {error && <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}
            <button className="btn-primary w-full" disabled={busy}>{busy ? "Saving…" : "Save and sign in"}</button>
            <p className="text-center text-sm"><Link className="text-slate-500 hover:text-slate-800" href="/login">Back to sign in</Link></p>
          </form>
        )}
      </div>
    </main>
  );
}
