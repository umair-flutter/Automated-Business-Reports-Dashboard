"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import {
  Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { useApp } from "@/components/AppContext";
import { NeedClient } from "@/components/Shell";
import { DateRangePicker, Empty, StatusBadge, presetRange, type Range } from "@/components/ui";
import { api, download, type Alert, type Goal, type Kpi, type Point, type Summary } from "@/lib/api";
import { SOURCE_COLORS, SOURCE_LABELS, fmt, pct } from "@/lib/format";

const CARD_ORDER = ["revenue", "orders", "ad_spend", "roas", "conversion_rate", "aov", "sessions", "cpa"];
const SOURCES = ["stripe", "shopify", "ga4", "meta_ads", "google_ads"];
const SERIES = "#2a78d6"; // categorical slot 1
const PREVIOUS = "#94a3b8";

export default function DashboardPage() {
  return <NeedClient><Dashboard /></NeedClient>;
}

function Dashboard() {
  const { client, isAdmin } = useApp();
  const [range, setRange] = useState<Range>(() => presetRange("30d"));
  const [sources, setSources] = useState<string[]>([]);
  const [metric, setMetric] = useState("revenue");
  const [summary, setSummary] = useState<Summary | null>(null);
  const [series, setSeries] = useState<Point[]>([]);
  const [prevSeries, setPrevSeries] = useState<Point[]>([]);
  const [goals, setGoals] = useState<Goal[]>([]);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const cid = client!.id;
  const connected = client!.connections.map((c) => c.source);
  const qs = useMemo(() => {
    const p = new URLSearchParams({ start: range.start, end: range.end });
    if (sources.length) p.set("sources", sources.join(","));
    return p.toString();
  }, [range, sources]);

  useEffect(() => {
    let live = true;
    setLoading(true);
    setError("");
    (async () => {
      try {
        const s = await api<Summary>(`/clients/${cid}/summary?${qs}`);
        const pq = new URLSearchParams(qs);
        pq.set("start", s.previous_period.start);
        pq.set("end", s.previous_period.end);
        const [ts, prev, g, a] = await Promise.all([
          api<Point[]>(`/clients/${cid}/timeseries?${qs}`),
          api<Point[]>(`/clients/${cid}/timeseries?${pq}`),
          api<Goal[]>(`/clients/${cid}/goals`),
          api<Alert[]>(`/clients/${cid}/alerts?limit=5`),
        ]);
        if (!live) return;
        setSummary(s); setSeries(ts); setPrevSeries(prev); setGoals(g); setAlerts(a);
      } catch (e) {
        if (live) setError((e as Error).message);
      } finally {
        if (live) setLoading(false);
      }
    })();
    return () => { live = false; };
  }, [cid, qs]);

  const kpis = useMemo(() => {
    const by = new Map((summary?.kpis ?? []).map((k) => [k.key, k]));
    return CARD_ORDER.map((k) => by.get(k)).filter(Boolean) as Kpi[];
  }, [summary]);
  const selected = summary?.kpis.find((k) => k.key === metric);
  const currency = client!.currency;

  const trend = series.map((p, i) => ({
    date: p.date,
    current: p[metric] as number | null,
    previous: (prevSeries[i]?.[metric] as number | null) ?? null,
  }));

  if (!connected.length) {
    return (
      <Empty title="No data sources connected yet">
        {isAdmin ? <>Go to <Link className="text-brand underline" href="/settings">Client settings</Link> to connect Stripe, Shopify, GA4, Meta or Google Ads — or switch on demo data.</> : "Your account manager is still setting things up."}
      </Empty>
    );
  }

  return (
    <div className="space-y-6">
      {/* Filters: one row above the charts */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="h1">Overview</h1>
          <p className="text-sm text-slate-500">
            {range.start} → {range.end} · vs previous {summary ? `${summary.previous_period.start} → ${summary.previous_period.end}` : "period"}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <DateRangePicker value={range} onChange={setRange} />
          <button className="btn-ghost" onClick={() => download(`/clients/${cid}/export.csv?${qs}`, `${client!.name}.csv`)}>Export CSV</button>
        </div>
      </div>
      <div className="flex flex-wrap gap-2">
        <button onClick={() => setSources([])}
          className={`badge border px-3 py-1 ${!sources.length ? "border-slate-800 bg-slate-800 text-white" : "border-slate-200 bg-white text-slate-600"}`}>
          All sources
        </button>
        {SOURCES.filter((s) => connected.includes(s)).map((s) => {
          const on = sources.includes(s);
          return (
            <button key={s} onClick={() => setSources(on ? sources.filter((x) => x !== s) : [...sources, s])}
              className={`badge gap-1.5 border px-3 py-1 ${on ? "border-slate-800 bg-slate-800 text-white" : "border-slate-200 bg-white text-slate-600"}`}>
              <span className="h-2 w-2 rounded-full" style={{ background: SOURCE_COLORS[s] }} />
              {SOURCE_LABELS[s]}
            </button>
          );
        })}
      </div>

      {error && <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>}

      {/* KPI cards */}
      <div className={`grid grid-cols-2 gap-3 lg:grid-cols-4 ${loading ? "opacity-60" : ""}`}>
        {kpis.map((k) => (
          <KpiCard key={k.key} kpi={k} currency={currency} active={metric === k.key} onClick={() => setMetric(k.key)} />
        ))}
        {!loading && !kpis.length && <div className="col-span-full"><Empty title="No data in this range">Try a wider date range, or run a sync from Client settings.</Empty></div>}
      </div>

      {/* Trend */}
      {kpis.length > 0 && (
        <div className="card p-5">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="font-semibold">{selected?.label ?? metric} per day</h2>
              <p className="text-xs text-slate-500">Click a card above to change the metric.</p>
            </div>
            <select className="input w-auto" value={metric} onChange={(e) => setMetric(e.target.value)}>
              {(summary?.kpis ?? []).map((k) => <option key={k.key} value={k.key}>{k.label}</option>)}
            </select>
          </div>
          <div className="h-72">
            <ResponsiveContainer>
              <LineChart data={trend} margin={{ top: 8, right: 12, left: 4, bottom: 0 }}>
                <CartesianGrid vertical={false} stroke="#eef0f3" />
                <XAxis dataKey="date" tickFormatter={(d: string) => d.slice(5)} tick={{ fontSize: 11, fill: "#64748b" }} tickLine={false} axisLine={false} minTickGap={24} />
                <YAxis tick={{ fontSize: 11, fill: "#64748b" }} tickLine={false} axisLine={false} width={64}
                  tickFormatter={(v: number) => fmt(v, selected?.format ?? "number", currency, true)} />
                <Tooltip formatter={(v: number, name: string) => [fmt(v, selected?.format ?? "number", currency), name]}
                  labelStyle={{ fontWeight: 600 }} contentStyle={{ borderRadius: 8, fontSize: 12 }} />
                <Legend iconType="plainline" wrapperStyle={{ fontSize: 12 }} />
                <Line name="This period" dataKey="current" stroke={SERIES} strokeWidth={2} dot={false} activeDot={{ r: 4 }} connectNulls />
                <Line name="Previous period" dataKey="previous" stroke={PREVIOUS} strokeWidth={2} strokeDasharray="4 4" dot={false} connectNulls />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-3">
        <SpendBySource cid={cid} range={range} currency={currency} connected={connected} />
        <div className="space-y-6">
          <GoalsPanel goals={goals} currency={currency} isAdmin={isAdmin} />
          <AlertsPanel alerts={alerts} />
        </div>
      </div>
    </div>
  );
}

function KpiCard({ kpi, currency, active, onClick }: { kpi: Kpi; currency: string; active: boolean; onClick: () => void }) {
  const ch = kpi.pct_change;
  // Spend volume is a budget choice, not good/bad — shown neutral.
  const neutral = ["ad_spend", "impressions", "clicks"].includes(kpi.key);
  const good = neutral || ch === null || Math.abs(ch) < 0.05 ? null : (ch > 0) === kpi.higher_is_better;
  return (
    <button onClick={onClick}
      className={`card p-4 text-left transition hover:border-slate-300 ${active ? "ring-2 ring-slate-800" : ""}`}>
      <div className="text-xs font-medium uppercase tracking-wide text-slate-500">{kpi.label}</div>
      <div className="mt-1.5 text-2xl font-semibold tabular-nums">{fmt(kpi.value, kpi.format, currency)}</div>
      <div className="mt-1 flex items-center gap-1.5 text-xs">
        <span className={`font-medium ${good === null ? "text-slate-500" : good ? "text-emerald-600" : "text-red-600"}`}>
          {ch === null ? "—" : `${ch >= 0 ? "▲" : "▼"} ${pct(ch)}`}
        </span>
        <span className="text-slate-400">vs {fmt(kpi.previous, kpi.format, currency, true)}</span>
      </div>
    </button>
  );
}

function SpendBySource({ cid, range, currency, connected }: { cid: number; range: Range; currency: string; connected: string[] }) {
  const ads = ["meta_ads", "google_ads"].filter((s) => connected.includes(s));
  const [data, setData] = useState<Record<string, number | string>[]>([]);
  useEffect(() => {
    if (!ads.length) return;
    let live = true;
    Promise.all(ads.map((s) => api<Point[]>(`/clients/${cid}/timeseries?start=${range.start}&end=${range.end}&sources=${s}`)))
      .then((res) => {
        if (!live) return;
        setData(res[0].map((p, i) => {
          const row: Record<string, number | string> = { date: p.date };
          ads.forEach((s, j) => { row[s] = (res[j][i]?.ad_spend as number) ?? 0; });
          return row;
        }));
      }).catch(() => {});
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cid, range.start, range.end, ads.join(",")]);

  return (
    <div className="card p-5 lg:col-span-2">
      <h2 className="font-semibold">Ad spend by platform</h2>
      <p className="mb-3 text-xs text-slate-500">Daily spend, stacked</p>
      {!ads.length ? (
        <p className="py-16 text-center text-sm text-slate-400">Connect Meta Ads or Google Ads to see spend.</p>
      ) : (
        <div className="h-64">
          <ResponsiveContainer>
            <BarChart data={data} margin={{ top: 4, right: 8, left: 4, bottom: 0 }}>
              <CartesianGrid vertical={false} stroke="#eef0f3" />
              <XAxis dataKey="date" tickFormatter={(d: string) => d.slice(5)} tick={{ fontSize: 11, fill: "#64748b" }} tickLine={false} axisLine={false} minTickGap={24} />
              <YAxis tick={{ fontSize: 11, fill: "#64748b" }} tickLine={false} axisLine={false} width={64} tickFormatter={(v: number) => fmt(v, "currency", currency, true)} />
              <Tooltip formatter={(v: number, n: string) => [fmt(v, "currency", currency), SOURCE_LABELS[n] ?? n]} contentStyle={{ borderRadius: 8, fontSize: 12 }} cursor={{ fill: "#f1f5f9" }} />
              <Legend formatter={(v: string) => SOURCE_LABELS[v] ?? v} wrapperStyle={{ fontSize: 12 }} />
              {ads.map((s, i) => (
                <Bar key={s} dataKey={s} stackId="spend" fill={SOURCE_COLORS[s]} stroke="#fff" strokeWidth={1}
                  radius={i === ads.length - 1 ? [4, 4, 0, 0] : [0, 0, 0, 0]} />
              ))}
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
}

function GoalsPanel({ goals, currency, isAdmin }: { goals: Goal[]; currency: string; isAdmin: boolean }) {
  return (
    <div className="card p-5">
      <div className="mb-3 flex items-center justify-between">
        <h2 className="font-semibold">Goals</h2>
        {isAdmin && <Link href="/settings#goals" className="text-xs text-brand">Manage</Link>}
      </div>
      {!goals.length && <p className="text-sm text-slate-400">No goals set.</p>}
      <div className="space-y-4">
        {goals.map((g) => {
          const p = Math.min(100, Math.max(0, g.pct_of_target ?? 0));
          return (
            <div key={g.id}>
              <div className="mb-1 flex items-center justify-between text-sm">
                <span className="font-medium">{g.label} <span className="font-normal text-slate-400">/ {g.period}</span></span>
                <StatusBadge status={g.status} />
              </div>
              <div className="h-2 overflow-hidden rounded-full bg-slate-100">
                <div className="h-full rounded-full bg-brand" style={{ width: `${p}%` }} />
              </div>
              <div className="mt-1 flex justify-between text-xs text-slate-500">
                <span>{fmt(g.actual, g.format, currency)} of {fmt(g.target, g.format, currency)}</span>
                {g.projected !== null && g.format !== "ratio" && g.format !== "percent" && (
                  <span>Projected {fmt(g.projected, g.format, currency, true)}</span>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function AlertsPanel({ alerts }: { alerts: Alert[] }) {
  return (
    <div className="card p-5">
      <div className="mb-3 flex items-center justify-between">
        <h2 className="font-semibold">Recent alerts</h2>
        <Link href="/alerts" className="text-xs text-brand">View all</Link>
      </div>
      {!alerts.length && <p className="text-sm text-slate-400">Nothing unusual. 🎉</p>}
      <ul className="space-y-3">
        {alerts.map((a) => (
          <li key={a.id} className="text-sm">
            <span className={`badge mr-2 ${a.kind === "connector_error" ? "bg-red-50 text-red-700" : "bg-amber-50 text-amber-700"}`}>
              {a.kind === "connector_error" ? "Sync error" : pct(a.pct_change)}
            </span>
            <span className="text-slate-600">{a.message}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
