"""Weekly report: compute numbers in Python, let the AI only *explain* them.

Flow:
1. build_facts() computes this week vs last week for every KPI, per-source
   breakdown and "driver" attributions — all as pre-formatted strings.
2. The AI receives ONLY that fact sheet and writes 5 bullets.
3. validate_numbers() rejects any bullet containing a number that is not in
   the fact sheet. One retry with feedback, then a deterministic template.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Client, Report
from app.services import llm
from app.services.fmt import direction, fmt_change, fmt_value
from app.services.metrics import KPIS, compute_kpis, pct_change, period_totals

log = logging.getLogger(__name__)

HEADLINE_KPIS = ["revenue", "orders", "aov", "net_revenue", "sessions", "conversion_rate",
                 "ad_spend", "roas", "platform_roas", "cpa", "cpc", "ctr"]
SOURCE_LABELS = {"stripe": "Stripe", "shopify": "Shopify", "ga4": "Google Analytics",
                 "meta_ads": "Meta Ads", "google_ads": "Google Ads"}
NEUTRAL_KPIS = {"ad_spend", "impressions", "clicks"}
AD_SOURCE_KPIS =["ad_spend", "platform_roas", "cpc", "cpa", "ad_purchases", "ctr"]
STORE_SOURCE_KPIS = ["revenue", "orders", "aov"]


def week_bounds(any_day_in_week: date) -> tuple[date, date]:
    start = any_day_in_week - timedelta(days=any_day_in_week.weekday())
    return start, start + timedelta(days=6)


def last_full_week(today: date) -> tuple[date, date]:
    return week_bounds(today - timedelta(days=7))


def _kpi_row(key: str, cur: dict, prev: dict, currency: str) -> dict | None:
    k = KPIS[key]
    c, p = cur.get(key), prev.get(key)
    if c is None and p is None:
        return None
    ch = pct_change(c, p)
    # Spend volume is a budget decision, not good or bad by itself — judge efficiency (ROAS/CPA) instead.
    neutral = key in NEUTRAL_KPIS
    good = None if neutral or ch is None or abs(ch) < 0.05 else (ch > 0) == k.higher_is_better
    return {"key": key, "label": k.label, "this_week": fmt_value(c, k.fmt, currency),
            "last_week": fmt_value(p, k.fmt, currency), "change": fmt_change(ch),
            "direction": direction(ch), "good": good, "_pct": ch, "_cur": c}


def build_facts(db: Session, client: Client, start: date, end: date) -> dict:
    p_start, p_end = start - timedelta(days=7), end - timedelta(days=7)
    cur_t, prev_t = period_totals(db, client.id, start, end), period_totals(db, client.id, p_start, p_end)
    cur, prev = compute_kpis(cur_t), compute_kpis(prev_t)
    cy = client.currency

    kpis = [r for r in (_kpi_row(k, cur, prev, cy) for k in HEADLINE_KPIS) if r]

    by_source, drivers = [], []
    src_totals = {}
    for src in SOURCE_LABELS:
        ct, pt = period_totals(db, client.id, start, end, [src]), period_totals(db, client.id, p_start, p_end, [src])
        if not ct and not pt:
            continue
        src_totals[src] = (ct, pt)
        keys = AD_SOURCE_KPIS if src in ("meta_ads", "google_ads") else (
            STORE_SOURCE_KPIS if src in ("stripe", "shopify") else ["sessions", "users", "conversions"])
        ck, pk = compute_kpis(ct), compute_kpis(pt)
        ck["conversions"], pk["conversions"] = ct.get("conversions"), pt.get("conversions")
        rows = []
        for key in keys:
            if key == "conversions":
                if ct.get("conversions") is None:
                    continue
                ch = pct_change(ct.get("conversions"), pt.get("conversions"))
                rows.append({"key": key, "label": "GA4 conversions", "this_week": fmt_value(ct.get("conversions"), "number"),
                             "last_week": fmt_value(pt.get("conversions"), "number"), "change": fmt_change(ch),
                             "direction": direction(ch)})
                continue
            r = _kpi_row(key, ck, pk, cy)
            if r:
                rows.append(r)
        by_source.append({"source": src, "label": SOURCE_LABELS[src], "kpis": rows})

    # Drivers: which source explains the change in revenue and in ad spend.
    for metric, label, srcs in (("revenue", "revenue", ("stripe", "shopify")),
                                ("ad_spend", "ad spend", ("meta_ads", "google_ads"))):
        total_delta = (cur_t.get(metric, 0) - prev_t.get(metric, 0))
        if abs(total_delta) < 0.01:
            continue
        for src in srcs:
            if src not in src_totals:
                continue
            ct, pt = src_totals[src]
            delta = ct.get(metric, 0) - pt.get(metric, 0)
            share = delta / total_delta * 100
            if abs(share) >= 20:
                sign = "+" if delta >= 0 else "-"
                drivers.append(
                    f"{SOURCE_LABELS[src]} {label} changed by {sign}{fmt_value(abs(delta), 'currency', cy)}, "
                    f"which is {share:.0f}% of the total {label} change of "
                    f"{'+' if total_delta >= 0 else '-'}{fmt_value(abs(total_delta), 'currency', cy)}"
                )

    # Biggest movers (sorted by absolute % change) help the AI prioritise.
    movers = sorted([r for r in kpis if r["_pct"] is not None], key=lambda r: abs(r["_pct"]), reverse=True)[:4]

    for r in kpis:
        r.pop("_pct", None), r.pop("_cur", None)
    for s in by_source:
        for r in s["kpis"]:
            r.pop("_pct", None), r.pop("_cur", None)

    return {
        "client": client.name,
        "currency": cy,
        "week": {"start": start.isoformat(), "end": end.isoformat()},
        "previous_week": {"start": p_start.isoformat(), "end": p_end.isoformat()},
        "kpis": kpis,
        "by_source": by_source,
        "drivers": drivers,
        "biggest_movers": [m["label"] for m in movers],
        "has_data": bool(cur_t),
    }


# ---------------------------------------------------------------- validation
NUM_RE = re.compile(r"(?<![A-Za-z])\d[\d,]*(?:\.\d+)?")


def _nums(text: str) -> list[str]:
    return [m.group(0).replace(",", "") for m in NUM_RE.finditer(text)]


def allowed_numbers(facts: dict) -> set[float]:
    blob = json.dumps(facts, ensure_ascii=False)
    return {float(n) for n in _nums(blob)} | {1, 2, 3, 4, 5, 7}  # small counts like "5 bullets", "7 days"


def _matches(token: str, allowed: set[float]) -> bool:
    n = float(token)
    decimals = len(token.split(".")[1]) if "." in token else 0
    return any(round(a, decimals) == n for a in allowed)


def validate_numbers(bullets: list[str], facts: dict) -> list[str]:
    """Return the list of numbers in the bullets that are NOT backed by the facts."""
    allowed = allowed_numbers(facts)
    return [tok for b in bullets for tok in _nums(b) if not _matches(tok, allowed)]


# ---------------------------------------------------------------- generation
SYSTEM = (
    "You are an analyst writing a short weekly performance summary for a business owner. "
    "You will receive a JSON fact sheet of numbers that were already calculated. "
    "Rules: write exactly 5 bullets in plain English, each one line, each starting with '- '. "
    "Use ONLY numbers that appear in the fact sheet, copied exactly as written (e.g. '+12.3%', '$1,234.56'). "
    "Never calculate, round differently, estimate or invent any number. "
    "Lead with the most important change, explain the likely reason using the 'drivers' and per-source data, "
    "and end with one practical suggestion. No headings, no preamble."
)


def _parse_bullets(text: str) -> list[str]:
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    bullets = [re.sub(r"^([-*•]|\d+[.)])\s*", "", l) for l in lines if re.match(r"^([-*•]|\d+[.)])\s", l)]
    return bullets[:5]


def template_bullets(facts: dict) -> list[str]:
    """Deterministic fallback summary built purely from fact strings."""
    if not facts["has_data"]:
        return ["No data was synced for this week yet — check that at least one connection is active."]
    k = {r["key"]: r for r in facts["kpis"]}
    out = []

    def line(key: str, prefix: str = "") -> str | None:
        r = k.get(key)
        if not r:
            return None
        verb = {"up": "rose", "down": "fell", "flat": "held steady"}[r["direction"]]
        tail = f" ({r['change']} vs {r['last_week']} last week)" if r["direction"] != "flat" else ""
        return f"{prefix}{r['label']} {verb} to {r['this_week']}{tail}."

    for key in ("revenue", "orders", "ad_spend", "roas", "conversion_rate", "sessions"):
        if (l := line(key)) and len(out) < 4:
            out.append(l)
    if facts["drivers"]:
        out.insert(1, facts["drivers"][0] + ".")
    out = out[:4]
    worst = [r for r in facts["kpis"] if r.get("good") is False]
    if worst:
        out.append(f"Watch {worst[0]['label']}: it moved {worst[0]['change']} in the wrong direction this week.")
    else:
        out.append("All headline metrics moved in the right direction — keep the current plan running.")
    return out[:5]


def generate_bullets(facts: dict) -> tuple[list[str], str, str | None]:
    """Returns (bullets, generated_by, validation_notes)."""
    if not facts["has_data"] or not llm.ai_enabled():
        return template_bullets(facts), "template", None if facts["has_data"] else "no data"
    prompt = "Fact sheet:\n" + json.dumps(facts, indent=2, ensure_ascii=False)
    notes = []
    for attempt in range(2):
        text = llm.complete(SYSTEM, prompt)
        if not text:
            notes.append("AI unavailable")
            break
        bullets = _parse_bullets(text)
        bad = validate_numbers(bullets, facts)
        if len(bullets) >= 3 and not bad:
            return bullets, llm.get_settings().ai_model, "; ".join(notes) or None
        notes.append(f"attempt {attempt + 1} rejected: unsupported numbers {bad[:8]}" if bad
                     else f"attempt {attempt + 1} rejected: only {len(bullets)} bullets")
        prompt += (f"\n\nYour previous answer used numbers that are not in the fact sheet: {bad}. "
                   "Rewrite it using only numbers copied exactly from the fact sheet.")
    log.warning("AI summary failed validation, using template: %s", notes)
    return template_bullets(facts), "template", "; ".join(notes)


def create_weekly_report(db: Session, client: Client, start: date, end: date, regenerate: bool = False) -> Report:
    existing = db.scalar(select(Report).where(
        Report.client_id == client.id, Report.period_start == start, Report.kind == "weekly"))
    if existing and not regenerate:
        return existing
    facts = build_facts(db, client, start, end)
    bullets, by, notes = generate_bullets(facts)
    if existing:
        existing.facts, existing.bullets, existing.generated_by, existing.validation_notes = facts, bullets, by, notes
        existing.period_end = end
        report = existing
    else:
        report = Report(client_id=client.id, kind="weekly", period_start=start, period_end=end,
                        facts=facts, bullets=bullets, generated_by=by, validation_notes=notes)
        db.add(report)
    db.commit()
    return report
