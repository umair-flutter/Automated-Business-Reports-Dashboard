"use client";

import { useState } from "react";
import { iso } from "@/lib/format";

export type Range = { start: string; end: string; preset: string };

const DAY = 86_400_000;

export function presetRange(preset: string): Range {
  const yesterday = new Date(Date.now() - DAY);
  const end = iso(yesterday);
  const back = (n: number) => iso(new Date(yesterday.getTime() - (n - 1) * DAY));
  switch (preset) {
    case "7d": return { start: back(7), end, preset };
    case "90d": return { start: back(90), end, preset };
    case "mtd": {
      const now = new Date();
      return { start: iso(new Date(now.getFullYear(), now.getMonth(), 1)), end, preset };
    }
    case "last_month": {
      const now = new Date();
      return { start: iso(new Date(now.getFullYear(), now.getMonth() - 1, 1)), end: iso(new Date(now.getFullYear(), now.getMonth(), 0)), preset };
    }
    default: return { start: back(30), end, preset: "30d" };
  }
}

const PRESETS = [
  ["7d", "Last 7 days"], ["30d", "Last 30 days"], ["90d", "Last 90 days"], ["mtd", "Month to date"], ["last_month", "Last month"],
];

export function DateRangePicker({ value, onChange }: { value: Range; onChange: (r: Range) => void }) {
  const [custom, setCustom] = useState(value.preset === "custom");
  return (
    <div className="flex flex-wrap items-center gap-2">
      <select className="input w-auto" value={custom ? "custom" : value.preset}
        onChange={(e) => {
          if (e.target.value === "custom") { setCustom(true); onChange({ ...value, preset: "custom" }); }
          else { setCustom(false); onChange(presetRange(e.target.value)); }
        }}>
        {PRESETS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        <option value="custom">Custom range…</option>
      </select>
      {custom && (
        <>
          <input type="date" className="input w-auto" value={value.start} max={value.end}
            onChange={(e) => onChange({ ...value, start: e.target.value, preset: "custom" })} />
          <span className="text-slate-400">→</span>
          <input type="date" className="input w-auto" value={value.end} min={value.start}
            onChange={(e) => onChange({ ...value, end: e.target.value, preset: "custom" })} />
        </>
      )}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <div className="card p-10 text-center">
      <p className="font-medium">{title}</p>
      {children && <div className="mt-2 text-sm text-slate-500">{children}</div>}
    </div>
  );
}

export function ErrorNote({ error }: { error: string }) {
  if (!error) return null;
  return <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p>;
}

export function StatusBadge({ status }: { status: string }) {
  const map: Record<string, [string, string]> = {
    ok: ["bg-emerald-50 text-emerald-700", "✓ Healthy"],
    success: ["bg-emerald-50 text-emerald-700", "✓ Success"],
    error: ["bg-red-50 text-red-700", "✕ Error"],
    failed: ["bg-red-50 text-red-700", "✕ Failed"],
    pending: ["bg-amber-50 text-amber-700", "● Pending"],
    not_connected: ["bg-slate-100 text-slate-500", "Not connected"],
    on_track: ["bg-emerald-50 text-emerald-700", "✓ On track"],
    behind: ["bg-red-50 text-red-700", "▼ Behind"],
    no_data: ["bg-slate-100 text-slate-500", "No data"],
  };
  const [cls, label] = map[status] ?? ["bg-slate-100 text-slate-600", status];
  return <span className={`badge ${cls}`}>{label}</span>;
}
