"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { auth } from "@/lib/api";
import { useApp } from "./AppContext";

const NAV = [
  { href: "/overview", label: "All clients", icon: "▤", admin: true },
  { href: "/dashboard", label: "Dashboard", icon: "▦" },
  { href: "/reports", label: "Weekly reports", icon: "✉" },
  { href: "/alerts", label: "Alerts", icon: "⚑" },
  { href: "/ask", label: "Ask your data", icon: "✦" },
  { href: "/settings", label: "Client settings", icon: "⚙", admin: true },
  { href: "/agency", label: "Agency & team", icon: "◎", admin: true },
  { href: "/account", label: "Your account", icon: "☺" },
];

export function Shell({ children }: { children: React.ReactNode }) {
  const { user, clients, client, setClientId, isAdmin } = useApp();
  const path = usePathname();
  const org = user.organization;
  const anyError = client?.connections.some((c) => c.status === "error");
  // Agency-wide pages don't belong to one client, so the picker would only confuse.
  const orgPage = ["/overview", "/agency", "/account"].some((p) => path.startsWith(p));

  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col border-r border-slate-200 bg-white md:flex">
        <div className="flex h-16 items-center gap-2 border-b border-slate-100 px-5">
          {org.logo_url ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={org.logo_url} alt={org.name} className="max-h-8 max-w-[160px] object-contain" />
          ) : (
            <>
              <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand text-sm font-bold text-white">{org.name[0]}</div>
              <span className="truncate font-semibold">{org.name}</span>
            </>
          )}
        </div>
        <nav className="flex-1 space-y-0.5 p-3">
          {NAV.filter((n) => !n.admin || isAdmin).map((n) => {
            const active = path.startsWith(n.href);
            return (
              <Link key={n.href} href={n.href}
                className={`flex items-center gap-3 rounded-lg px-3 py-2 text-sm ${active ? "bg-slate-100 font-medium text-slate-900" : "text-slate-600 hover:bg-slate-50"}`}>
                <span className="w-4 text-center text-slate-400">{n.icon}</span>
                {n.label}
              </Link>
            );
          })}
        </nav>
        <div className="border-t border-slate-100 p-4 text-xs text-slate-500">
          <div className="truncate font-medium text-slate-700">{user.name || user.email}</div>
          <div className="mb-2 truncate">{user.role === "admin" ? "Admin" : "Client view · read-only"}</div>
          <button className="text-slate-500 underline hover:text-slate-800" onClick={() => { auth.clear(); localStorage.removeItem("abr_client"); window.location.href = "/login"; }}>
            Sign out
          </button>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-10 flex h-16 items-center gap-3 border-b border-slate-200 bg-white/90 px-4 backdrop-blur md:px-8">
          {orgPage ? (
            <span className="font-medium">{org.name}</span>
          ) : clients.length > 1 ? (
            <select className="input max-w-xs font-medium" value={client?.id ?? ""} onChange={(e) => setClientId(Number(e.target.value))}>
              {clients.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
          ) : (
            <span className="font-medium">{client?.name ?? "No clients yet"}</span>
          )}
          {anyError && !orgPage && (
            <Link href={isAdmin ? "/settings" : "/alerts"} className="badge bg-red-50 text-red-700">⚠ A data source is failing</Link>
          )}
          <nav className="ml-auto flex gap-1 overflow-x-auto md:hidden">
            {NAV.filter((n) => !n.admin || isAdmin).map((n) => (
              <Link key={n.href} href={n.href} title={n.label} className={`rounded px-2 py-1 ${path.startsWith(n.href) ? "bg-slate-100" : ""}`}>{n.icon}</Link>
            ))}
          </nav>
        </header>
        <main className="mx-auto w-full max-w-7xl flex-1 p-4 md:p-8">{children}</main>
      </div>
    </div>
  );
}

export function NeedClient({ children }: { children: React.ReactNode }) {
  const { client, isAdmin } = useApp();
  if (!client) {
    return (
      <div className="card mx-auto max-w-lg p-8 text-center">
        <h2 className="h1 mb-2">No client yet</h2>
        <p className="mb-5 text-sm text-slate-500">Create your first client and connect a data source (or turn on demo data) to see numbers here.</p>
        {isAdmin && <Link href="/agency" className="btn-primary">Add a client</Link>}
      </div>
    );
  }
  return <>{children}</>;
}
