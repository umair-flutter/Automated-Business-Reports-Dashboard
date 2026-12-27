"use client";

import { useCallback, useEffect, useState } from "react";
import { useApp } from "@/components/AppContext";
import { NeedClient } from "@/components/Shell";
import { Empty, ErrorNote } from "@/components/ui";
import { api, auth, download, type FactRow, type Report } from "@/lib/api";

export default function ReportsPage() {
  return <NeedClient><Reports /></NeedClient>;
}

function Reports() {
  const { client, user, isAdmin } = useApp();
  const cid = client!.id;
  const [list, setList] = useState<Report[]>([]);
  const [current, setCurrent] = useState<Report | null>(null);
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState("");
  const [error, setError] = useState("");

  const open = useCallback(async (id: number) => {
    setCurrent(await api<Report>(`/clients/${cid}/reports/${id}`));
  }, [cid]);

  const load = useCallback(async () => {
    const rs = await api<Report[]>(`/clients/${cid}/reports`);
    setList(rs);
    if (rs[0]) await open(rs[0].id); else setCurrent(null);
  }, [cid, open]);

  useEffect(() => { load().catch((e) => setError(e.message)); }, [load]);

  async function run(label: string, fn: () => Promise<unknown>) {
    setBusy(label); setError(""); setMsg("");
    try { await fn(); } catch (e) { setError((e as Error).message); } finally { setBusy(""); }
  }

  const generate = (regenerate: boolean) => run("gen", async () => {
    const r = await api<Report>(`/clients/${cid}/reports`, { method: "POST", json: { regenerate } });
    await load();
    await open(r.id);
    setMsg(regenerate ? "Summary regenerated." : "Report ready.");
  });

  const send = (testOnly: boolean) => run(testOnly ? "test" : "send", async () => {
    await api(`/clients/${cid}/reports/${current!.id}/send`, { method: "POST", json: testOnly ? { to: [user.email] } : {} });
    setMsg(testOnly ? `Test sent to ${user.email}.` : `Sent to ${client!.report_emails.join(", ")}.`);
    if (!testOnly) await load();
  });

  const preview = () => run("preview", async () => {
    const res = await fetch(`/api/clients/${cid}/reports/${current!.id}/email-preview`, { headers: { Authorization: `Bearer ${auth.token}` } });
    const w = window.open("", "_blank");
    w?.document.write(await res.text());
    w?.document.close();
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="h1">Weekly reports</h1>
          <p className="text-sm text-slate-500">Sent automatically every Monday at 8am ({client!.timezone}). AI explains the numbers — it never calculates them.</p>
        </div>
        {isAdmin && <button className="btn-primary" disabled={!!busy} onClick={() => generate(false)}>{busy === "gen" ? "Generating…" : "Generate last week"}</button>}
      </div>
      <ErrorNote error={error} />
      {msg && <p className="rounded-lg bg-emerald-50 px-3 py-2 text-sm text-emerald-700">{msg}</p>}

      {!list.length ? (
        <Empty title="No reports yet">The first report is created next Monday — or generate one now.</Empty>
      ) : (
        <div className="grid gap-6 lg:grid-cols-[220px_1fr]">
          <ul className="card h-fit divide-y divide-slate-100">
            {list.map((r) => (
              <li key={r.id}>
                <button onClick={() => open(r.id)} className={`w-full px-4 py-3 text-left text-sm ${current?.id === r.id ? "bg-slate-50 font-medium" : "hover:bg-slate-50"}`}>
                  Week of {r.period_start}
                  <div className="text-xs font-normal text-slate-400">{r.emailed_at ? "✉ Emailed" : "Not sent"}</div>
                </button>
              </li>
            ))}
          </ul>

          {current && (
            <div className="space-y-6">
              <div className="card p-6">
                <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <h2 className="text-lg font-semibold">{current.period_start} → {current.period_end}</h2>
                    <p className="text-xs text-slate-500">
                      Written by {current.generated_by === "template" ? "built-in template (no AI key / AI output rejected)" : current.generated_by}
                      {current.validation_notes && <> · <span title={current.validation_notes}>validation notes</span></>}
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <button className="btn-ghost" onClick={() => download(`/clients/${cid}/reports/${current.id}/pdf`, `report-${current.period_start}.pdf`, true)}>PDF</button>
                    <button className="btn-ghost" disabled={!!busy} onClick={preview}>Email preview</button>
                    {isAdmin && <>
                      <button className="btn-ghost" disabled={!!busy} onClick={() => generate(true)}>Rewrite summary</button>
                      <button className="btn-ghost" disabled={!!busy} onClick={() => send(true)}>{busy === "test" ? "Sending…" : "Send test to me"}</button>
                      <button className="btn-primary" disabled={!!busy || !client!.report_emails.length} title={client!.report_emails.length ? "" : "Add report emails in settings"}
                        onClick={() => send(false)}>{busy === "send" ? "Sending…" : "Send to client"}</button>
                    </>}
                  </div>
                </div>
                <ul className="space-y-2.5">
                  {current.bullets.map((b, i) => (
                    <li key={i} className="flex gap-3 text-[15px] leading-relaxed"><span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-brand" />{b}</li>
                  ))}
                </ul>
              </div>
              {current.facts && <FactTable title="Key metrics" rows={current.facts.kpis} />}
              {current.facts?.by_source.map((s) => s.kpis.length > 0 && <FactTable key={s.source} title={s.label} rows={s.kpis} />)}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function FactTable({ title, rows }: { title: string; rows: FactRow[] }) {
  return (
    <div className="card overflow-hidden">
      <div className="border-b border-slate-100 px-5 py-3 font-semibold">{title}</div>
      <table className="w-full text-sm">
        <thead className="bg-slate-50 text-xs text-slate-500">
          <tr><th className="px-5 py-2 text-left font-medium">Metric</th><th className="px-5 py-2 text-right font-medium">This week</th>
            <th className="px-5 py-2 text-right font-medium">Last week</th><th className="px-5 py-2 text-right font-medium">Change</th></tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {rows.map((r) => (
            <tr key={r.key}>
              <td className="px-5 py-2">{r.label}</td>
              <td className="px-5 py-2 text-right font-medium tabular-nums">{r.this_week}</td>
              <td className="px-5 py-2 text-right tabular-nums text-slate-500">{r.last_week}</td>
              <td className={`px-5 py-2 text-right tabular-nums ${r.good === true ? "text-emerald-600" : r.good === false ? "text-red-600" : "text-slate-500"}`}>{r.change}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
