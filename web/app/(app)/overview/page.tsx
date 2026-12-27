"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useApp } from "@/components/AppContext";
import { Empty, ErrorNote } from "@/components/ui";
import { api, type Overview, type OverviewKpi, type OverviewRow } from "@/lib/api";
import { SOURCE_LABELS, fmt, pct, timeAgo } from "@/lib/format";

const WINDOWS = [[7, "Last 7 days"], [30, "Last 30 days"], [90, "Last 90 days"]] as const;

export default function OverviewPage() {
  const { isAdmin } = useApp();
  if (!isAdmin) return <p className="text-sm text-slate-500">Only admins can see the agency overview.</p>;
  return <AgencyOverview />;
}

function AgencyOverview() {
  const { setClientId } = useApp();
  const router = useRouter();
  const [days, setDays] = useState(7);
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    setError("");
    api<Overview>(`/overview?days=${days}`)
      .then((d) => live && setData(d))
      .catch((e) => live && setError(e.message));
    return () => { live = false; };
  }, [days]);

  const open = (id: number, page = "/dashboard") => { setClientId(id); router.push(page); };
  const rows = data?.clients ?? [];
  const attention = rows.filter((r) => r.health === "error" || r.open_alerts > 0).length;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="h1">All clients</h1>
          <p className="text-sm text-slate-500">Each client&apos;s headline numbers vs the previous period, in its own currency and timezone.</p>
        </div>
        <select className="input w-auto" value={days} onChange={(e) => setDays(Number(e.target.value))} aria-label="Period">
          {WINDOWS.map(([d, l]) => <option key={d} value={d}>{l}</option>)}
        </select>
      </div>
      <ErrorNote error={error} />

      {data && rows.length > 0 && (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
          <Stat label="Active clients" value={String(rows.length)} />
          <Stat label="Need attention" value={String(attention)} tone={attention ? "bad" : "good"} />
          <Stat label="Open alerts" value={String(rows.reduce((s, r) => s + r.open_alerts, 0))} />
          <Stat label="Failing data sources" value={String(rows.reduce((s, r) => s + r.failing_sources.length, 0))}
            tone={rows.some((r) => r.failing_sources.length) ? "bad" : "good"} />
        </div>
      )}

      {!data ? <p className="text-sm text-slate-400">Loading…</p> : !rows.length ? (
        <Empty title="No clients yet">
          <Link href="/agency" className="text-brand underline">Add your first client</Link> and connect a data source, or switch on demo data.
        </Empty>
      ) : (
        <div className="card overflow-x-auto">
          <table className="w-full min-w-[860px] text-sm">
            <thead className="bg-slate-50 text-xs text-slate-500">
              <tr>
                <th className="px-4 py-2.5 text-left font-medium">Client</th>
                {data.kpis.map((k) => <th key={k.key} className="px-4 py-2.5 text-right font-medium">{k.label}</th>)}
                <th className="px-4 py-2.5 text-left font-medium">Health</th>
                <th />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map((r) => <Row key={r.id} row={r} kpis={data.kpis} onOpen={open} />)}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function Stat({ label, value, tone }: { label: string; value: string; tone?: "good" | "bad" }) {
  return (
    <div className="card p-4">
      <div className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</div>
      <div className={`mt-1 text-2xl font-semibold tabular-nums ${tone === "bad" ? "text-red-600" : ""}`}>{value}</div>
    </div>
  );
}

function Row({ row, kpis, onOpen }: { row: OverviewRow; kpis: OverviewKpi[]; onOpen: (id: number, page?: string) => void }) {
  return (
    <tr className="hover:bg-slate-50/60">
      <td className="px-4 py-3">
        <button className="text-left font-medium hover:text-brand" onClick={() => onOpen(row.id)}>{row.name}</button>
        <div className="text-xs text-slate-400">{row.sources.map((s) => SOURCE_LABELS[s] ?? s).join(" · ") || "No sources"}</div>
      </td>
      {kpis.map((k) => {
        const cell = row.kpis[k.key];
        const ch = cell?.pct_change ?? null;
        const neutral = k.key === "ad_spend";
        const good = neutral || ch === null || Math.abs(ch) < 0.05 ? null : (ch > 0) === k.higher_is_better;
        return (
          <td key={k.key} className="px-4 py-3 text-right tabular-nums">
            <div className="font-medium">{fmt(cell?.value ?? null, k.format, row.currency, true)}</div>
            <div className={`text-xs ${good === null ? "text-slate-400" : good ? "text-emerald-600" : "text-red-600"}`}>
              {ch === null ? "—" : `${ch >= 0 ? "▲" : "▼"} ${pct(ch)}`}
            </div>
          </td>
        );
      })}
      <td className="px-4 py-3">
        {row.health === "error" ? (
          <button onClick={() => onOpen(row.id, "/settings")} className="badge bg-red-50 text-red-700">✕ {row.failing_sources.map((s) => SOURCE_LABELS[s] ?? s).join(", ")} failing</button>
        ) : row.health === "setup" ? (
          <button onClick={() => onOpen(row.id, "/settings")} className="badge bg-slate-100 text-slate-600">Needs setup</button>
        ) : (
          <span className="badge bg-emerald-50 text-emerald-700">✓ Healthy</span>
        )}
        {row.open_alerts > 0 && (
          <button onClick={() => onOpen(row.id, "/alerts")} className="badge ml-1 bg-amber-50 text-amber-700">{row.open_alerts} alert{row.open_alerts > 1 ? "s" : ""}</button>
        )}
        <div className="mt-0.5 text-xs text-slate-400">Synced {timeAgo(row.last_synced_at)}</div>
      </td>
      <td className="px-4 py-3 text-right">
        <button className="btn-ghost px-2.5 py-1.5 text-xs" onClick={() => onOpen(row.id)}>Open →</button>
      </td>
    </tr>
  );
}
