"use client";

import { useEffect, useRef, useState } from "react";
import { useApp } from "@/components/AppContext";
import { NeedClient } from "@/components/Shell";
import { api, type AskResult } from "@/lib/api";

const EXAMPLES = [
  "Which day had the highest revenue in the last 30 days?",
  "Compare Meta and Google ad spend by month",
  "What was our ROAS each week for the last 8 weeks?",
  "How many orders did we get on weekends vs weekdays last month?",
];

type Turn = { q: string; result?: AskResult; error?: string };

export default function AskPage() {
  return <NeedClient><Ask /></NeedClient>;
}

function Ask() {
  const { client } = useApp();
  const cid = client!.id;
  const [aiOn, setAiOn] = useState<boolean | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api<{ enabled: boolean }>(`/clients/${cid}/ai-status`).then((r) => setAiOn(r.enabled)).catch(() => setAiOn(false));
    setTurns([]);
  }, [cid]);
  useEffect(() => {
    if (turns.length) endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns]);

  async function ask(question: string) {
    if (!question.trim() || busy) return;
    setBusy(true);
    setQ("");
    setTurns((t) => [...t, { q: question }]);
    try {
      const result = await api<AskResult>(`/clients/${cid}/ask`, { method: "POST", json: { question } });
      setTurns((t) => t.map((x, i) => (i === t.length - 1 ? { ...x, result } : x)));
    } catch (e) {
      setTurns((t) => t.map((x, i) => (i === t.length - 1 ? { ...x, error: (e as Error).message } : x)));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto flex max-w-4xl flex-col gap-5">
      <div>
        <h1 className="h1">Ask your data</h1>
        <p className="text-sm text-slate-500">Ask in plain English. The AI writes a read-only SQL query against {client!.name}&apos;s data only; you can see the query it ran.</p>
      </div>
      {aiOn === false && (
        <p className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800">AI is not configured on the server. Set <code>ANTHROPIC_API_KEY</code> in the backend environment to enable this feature.</p>
      )}

      {!turns.length && (
        <div className="grid gap-2 sm:grid-cols-2">
          {EXAMPLES.map((e) => (
            <button key={e} disabled={!aiOn} onClick={() => ask(e)} className="card p-3 text-left text-sm text-slate-600 hover:border-slate-300 disabled:opacity-50">{e}</button>
          ))}
        </div>
      )}

      <div className="space-y-5">
        {turns.map((t, i) => (
          <div key={i} className="space-y-2">
            <div className="ml-auto w-fit max-w-[80%] rounded-2xl rounded-br-sm bg-slate-800 px-4 py-2 text-sm text-white">{t.q}</div>
            {!t.result && !t.error && <div className="text-sm text-slate-400">Thinking…</div>}
            {t.error && <div className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{t.error}</div>}
            {t.result && <Answer r={t.result} />}
          </div>
        ))}
        <div ref={endRef} />
      </div>

      <form onSubmit={(e) => { e.preventDefault(); ask(q); }} className="sticky bottom-4 flex gap-2 rounded-xl border border-slate-200 bg-white p-2 shadow-md">
        <input className="flex-1 bg-transparent px-2 text-sm outline-none" placeholder="e.g. What were our top 5 revenue days this quarter?"
          value={q} onChange={(e) => setQ(e.target.value)} disabled={!aiOn} maxLength={500} />
        <button className="btn-primary" disabled={busy || !aiOn || !q.trim()}>{busy ? "…" : "Ask"}</button>
      </form>
    </div>
  );
}

function Answer({ r }: { r: AskResult }) {
  const [showSql, setShowSql] = useState(false);
  return (
    <div className="card p-4">
      {r.answer && <p className="mb-3 text-[15px] leading-relaxed">{r.answer}</p>}
      {r.rows.length > 0 && (
        <div className="max-h-80 overflow-auto rounded-lg border border-slate-100">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-slate-50 text-xs text-slate-500">
              <tr>{r.columns.map((c) => <th key={c} className="px-3 py-2 text-left font-medium">{c}</th>)}</tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {r.rows.slice(0, 200).map((row, i) => (
                <tr key={i}>{row.map((v, j) => (
                  <td key={j} className="px-3 py-1.5 tabular-nums">{typeof v === "number" ? v.toLocaleString(undefined, { maximumFractionDigits: 2 }) : String(v ?? "")}</td>
                ))}</tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <button className="mt-2 text-xs text-slate-500 underline" onClick={() => setShowSql(!showSql)}>{showSql ? "Hide" : "Show"} SQL</button>
      {showSql && <pre className="mt-2 overflow-auto rounded-lg bg-slate-900 p-3 text-xs text-slate-100">{r.sql}</pre>}
    </div>
  );
}
