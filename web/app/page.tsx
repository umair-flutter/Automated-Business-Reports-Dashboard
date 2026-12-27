/* eslint-disable @next/next/no-img-element */
import Link from "next/link";
import { PRODUCT_NAME } from "@/lib/brand";

// Edit plans and prices here; they are the only place pricing appears.
const PLANS = [
  {
    name: "Starter", price: "$29", per: "/month", blurb: "One business that wants its numbers in one place.",
    features: ["1 business", "All 5 data sources", "Live dashboard + CSV export", "Weekly AI email report", "Anomaly alerts"],
    cta: "Start free", highlight: false,
  },
  {
    name: "Agency", price: "$99", per: "/month", blurb: "Agencies reporting to clients every week.",
    features: ["Up to 10 clients", "Everything in Starter", "Client logins (read-only)", "Branded PDF reports", "Goals + Slack digest"],
    cta: "Start free", highlight: true,
  },
  {
    name: "White-label Pro", price: "$249", per: "/month", blurb: "Resell it under your own brand.",
    features: ["Unlimited clients", "Your logo, colour and footer everywhere", "\u201CAsk your data\u201D AI analyst", "Priority support", "Self-host option"],
    cta: "Talk to us", highlight: false,
  },
];

const FEATURES = [
  { icon: "⇄", title: "5 sources, one table", text: "Stripe, Shopify, Google Analytics 4, Meta Ads and Google Ads pulled every night at 2am in each client's timezone. Re-syncs never double-count." },
  { icon: "✉", title: "A report that writes itself", text: "Every Monday, an AI-written summary with a chart and branded PDF lands in your client's inbox. Every number in it is checked against the data." },
  { icon: "⚑", title: "Alerts before clients notice", text: "Revenue drops, spend spikes or a connector stops sending data: you get an email the same morning, not at month-end." },
  { icon: "✦", title: "Ask your data", text: "\u201CWhich day had the best ROAS last month?\u201D Plain-English questions, answered from your own numbers, with the SQL shown." },
  { icon: "◎", title: "Built for agencies", text: "One login for every client, a portfolio view of who needs attention, and read-only client logins under your brand." },
  { icon: "◈", title: "Goals with projections", text: "Set monthly revenue or ROAS targets and see if you're on track to hit them, before the month is over." },
];

const STEPS = [
  ["Connect", "Paste an API key for each source, or switch on demo data to explore. Click Test, then Backfill 90 days."],
  ["Watch", "The dashboard fills in. KPIs compare against the previous period, and alerts flag anything unusual."],
  ["Relax on Mondays", "Reports go out automatically, branded as you, with numbers you never had to copy into a spreadsheet."],
];

const FAQ = [
  ["Do I need an AI key?", "No. Without one, reports use a built-in template that's still accurate. Add a Claude API key to get written analysis and \u201CAsk your data\u201D."],
  ["Is my data safe?", "Connector keys are encrypted at rest and never shown again after saving. Client logins only ever see their own business. AI questions run read-only against one client's numbers."],
  ["Can my clients see your brand?", "No. On the White-label plan, the dashboard, emails and PDFs show your agency name, logo and colours."],
  ["Can I self-host it?", "Yes. It ships as Docker containers (FastAPI, Next.js, Postgres) and runs on Supabase, Render, Railway, Fly or any VPS."],
];

export default function Landing() {
  return (
    <div className="bg-white text-slate-900">
      <header className="sticky top-0 z-20 border-b border-slate-100 bg-white/90 backdrop-blur">
        <div className="mx-auto flex h-16 max-w-6xl items-center gap-6 px-5">
          <Link href="/" className="flex items-center gap-2 font-semibold">
            <span className="flex h-8 w-8 items-center justify-center rounded-lg bg-brand text-sm font-bold text-white">R</span>
            {PRODUCT_NAME}
          </Link>
          <nav className="hidden gap-6 text-sm text-slate-600 md:flex">
            <a href="#features" className="hover:text-slate-900">Features</a>
            <a href="#how" className="hover:text-slate-900">How it works</a>
            <a href="#pricing" className="hover:text-slate-900">Pricing</a>
            <a href="#faq" className="hover:text-slate-900">FAQ</a>
          </nav>
          <div className="ml-auto flex items-center gap-2">
            <Link href="/login" className="btn-ghost">Sign in</Link>
            <Link href="/login?mode=signup" className="btn-primary hidden sm:inline-flex">Start free</Link>
          </div>
        </div>
      </header>

      <section className="relative overflow-hidden bg-gradient-to-b from-indigo-50/70 to-white">
        <div className="mx-auto max-w-6xl px-5 pb-16 pt-16 text-center md:pt-24">
          <p className="mx-auto mb-4 inline-flex rounded-full border border-indigo-200 bg-white px-3 py-1 text-xs font-medium text-indigo-700">
            For e-commerce owners, SaaS founders and marketing agencies
          </p>
          <h1 className="mx-auto max-w-3xl text-4xl font-bold tracking-tight md:text-6xl">
            Every client&apos;s numbers in one place. <span className="text-brand">Reports that write themselves.</span>
          </h1>
          <p className="mx-auto mt-5 max-w-2xl text-lg text-slate-600">
            Revenue, traffic and ad spend from Stripe, Shopify, GA4, Meta and Google Ads, synced every night.
            An AI-written report every Monday, and alerts the moment something looks off.
          </p>
          <div className="mt-8 flex flex-wrap justify-center gap-3">
            <Link href="/login" className="btn-primary px-5 py-3 text-base">Try the live demo →</Link>
            <Link href="/login?mode=signup" className="btn-ghost px-5 py-3 text-base">Create a free workspace</Link>
          </div>
          <p className="mt-3 text-xs text-slate-500">Demo opens in one click, no sign-up needed.</p>
          <div className="mx-auto mt-12 max-w-5xl overflow-hidden rounded-xl border border-slate-200 bg-white shadow-2xl shadow-indigo-900/10">
            <div className="flex h-8 items-center gap-1.5 border-b border-slate-100 bg-slate-50 px-3">
              <span className="h-2.5 w-2.5 rounded-full bg-slate-300" /><span className="h-2.5 w-2.5 rounded-full bg-slate-300" /><span className="h-2.5 w-2.5 rounded-full bg-slate-300" />
            </div>
            <img src="/screenshots/dashboard.png" alt="Dashboard showing KPI cards, a revenue trend and ad spend by platform" className="w-full" />
          </div>
        </div>
      </section>

      <section className="border-y border-slate-100 bg-slate-50/60">
        <div className="mx-auto grid max-w-6xl grid-cols-2 gap-6 px-5 py-10 text-center md:grid-cols-4">
          {[["5", "data sources"], ["17", "KPIs, calculated correctly"], ["2am", "nightly sync, client time"], ["0", "spreadsheets to update"]].map(([n, l]) => (
            <div key={l}><div className="text-3xl font-bold text-brand">{n}</div><div className="mt-1 text-sm text-slate-600">{l}</div></div>
          ))}
        </div>
      </section>

      <section id="features" className="mx-auto max-w-6xl scroll-mt-20 px-5 py-20">
        <h2 className="text-center text-3xl font-bold tracking-tight">Everything a weekly client report needs</h2>
        <p className="mx-auto mt-3 max-w-2xl text-center text-slate-600">Stop copying numbers from five dashboards into a slide deck every Monday morning.</p>
        <div className="mt-12 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map((f) => (
            <div key={f.title} className="card p-6">
              <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-lg bg-indigo-50 text-lg text-brand">{f.icon}</div>
              <h3 className="font-semibold">{f.title}</h3>
              <p className="mt-1.5 text-sm leading-relaxed text-slate-600">{f.text}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="bg-slate-50/60">
        <div className="mx-auto grid max-w-6xl items-center gap-10 px-5 py-20 lg:grid-cols-2">
          <div>
            <h2 className="text-3xl font-bold tracking-tight">See every client at a glance</h2>
            <p className="mt-3 text-slate-600">The agency view shows each client&apos;s revenue, spend and ROAS against last period, with open alerts and broken connectors, so you know who to call first.</p>
            <ul className="mt-6 space-y-2 text-sm text-slate-700">
              {["Each client in its own currency and timezone", "Health badge when a data source fails", "One click into any client's full dashboard"].map((t) => (
                <li key={t} className="flex gap-2"><span className="text-emerald-600">✓</span>{t}</li>
              ))}
            </ul>
          </div>
          <img src="/screenshots/overview.png" alt="Agency overview listing every client with KPIs and health" className="rounded-xl border border-slate-200 shadow-xl" />
        </div>
        <div className="mx-auto grid max-w-6xl items-center gap-10 px-5 pb-20 lg:grid-cols-2">
          <img src="/screenshots/report.png" alt="Weekly report with AI summary bullets and metric tables" className="order-2 rounded-xl border border-slate-200 shadow-xl lg:order-1" />
          <div className="order-1 lg:order-2">
            <h2 className="text-3xl font-bold tracking-tight">AI that explains, never invents</h2>
            <p className="mt-3 text-slate-600">Every number is calculated in code first. The AI only writes the explanation, and any figure it mentions that isn&apos;t in the data is rejected automatically.</p>
            <ul className="mt-6 space-y-2 text-sm text-slate-700">
              {["5 clear bullets: what changed, why, and what to do", "Branded PDF and chart attached", "Falls back to a safe template if AI is unavailable"].map((t) => (
                <li key={t} className="flex gap-2"><span className="text-emerald-600">✓</span>{t}</li>
              ))}
            </ul>
          </div>
        </div>
      </section>

      <section id="how" className="mx-auto max-w-6xl scroll-mt-20 px-5 py-20">
        <h2 className="text-center text-3xl font-bold tracking-tight">Live in 10 minutes</h2>
        <div className="mt-12 grid gap-6 md:grid-cols-3">
          {STEPS.map(([t, d], i) => (
            <div key={t} className="relative rounded-xl border border-slate-200 p-6">
              <div className="mb-3 flex h-8 w-8 items-center justify-center rounded-full bg-brand text-sm font-bold text-white">{i + 1}</div>
              <h3 className="font-semibold">{t}</h3>
              <p className="mt-1.5 text-sm text-slate-600">{d}</p>
            </div>
          ))}
        </div>
      </section>

      <section id="pricing" className="scroll-mt-20 bg-slate-50/60">
        <div className="mx-auto max-w-6xl px-5 py-20">
          <h2 className="text-center text-3xl font-bold tracking-tight">Simple pricing</h2>
          <p className="mt-3 text-center text-slate-600">Free to try, no credit card needed.</p>
          <div className="mt-12 grid gap-6 lg:grid-cols-3">
            {PLANS.map((p) => (
              <div key={p.name} className={`card flex flex-col p-7 ${p.highlight ? "ring-2 ring-brand" : ""}`}>
                {p.highlight && <span className="badge mb-3 w-fit bg-indigo-50 text-indigo-700">Most popular</span>}
                <h3 className="text-lg font-semibold">{p.name}</h3>
                <p className="mt-1 text-sm text-slate-500">{p.blurb}</p>
                <p className="mt-5"><span className="text-4xl font-bold">{p.price}</span><span className="text-slate-500">{p.per}</span></p>
                <ul className="mt-6 flex-1 space-y-2 text-sm">
                  {p.features.map((f) => <li key={f} className="flex gap-2"><span className="text-emerald-600">✓</span>{f}</li>)}
                </ul>
                <Link href="/login?mode=signup" className={`${p.highlight ? "btn-primary" : "btn-ghost"} mt-7 w-full`}>{p.cta}</Link>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section id="faq" className="mx-auto max-w-3xl scroll-mt-20 px-5 py-20">
        <h2 className="text-center text-3xl font-bold tracking-tight">Questions</h2>
        <div className="mt-10 divide-y divide-slate-200 rounded-xl border border-slate-200">
          {FAQ.map(([q, a]) => (
            <details key={q} className="group p-5">
              <summary className="flex cursor-pointer list-none items-center justify-between font-medium">
                {q}<span className="text-slate-400 transition group-open:rotate-45">+</span>
              </summary>
              <p className="mt-2 text-sm leading-relaxed text-slate-600">{a}</p>
            </details>
          ))}
        </div>
      </section>

      <section className="px-5 pb-20">
        <div className="mx-auto max-w-4xl rounded-2xl bg-brand px-8 py-12 text-center text-white">
          <h2 className="text-3xl font-bold tracking-tight">See it with real-looking data</h2>
          <p className="mx-auto mt-2 max-w-xl text-white/80">Two demo clients, 90 days of history, alerts and a weekly report, ready to explore.</p>
          <Link href="/login" className="btn mt-6 bg-white px-5 py-3 text-base text-slate-900 hover:bg-slate-100">Open the live demo →</Link>
        </div>
      </section>

      <footer className="border-t border-slate-100">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-5 py-8 text-sm text-slate-500">
          <span>© {new Date().getFullYear()} {PRODUCT_NAME} · Automated business reports</span>
          <span className="flex gap-5"><a href="#pricing">Pricing</a><Link href="/login">Sign in</Link></span>
        </div>
      </footer>
    </div>
  );
}
