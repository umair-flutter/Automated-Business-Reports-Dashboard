"""Renders reports: PNG charts, branded HTML email and white-label PDF."""
from __future__ import annotations

import io
import logging
from datetime import date, timedelta
from html import escape

import httpx
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Client, Organization, Report
from app.services.metrics import timeseries

log = logging.getLogger(__name__)


# ------------------------------------------------------------------ charts
def weekly_chart_png(db: Session, client: Client, start: date, end: date, color: str = "#4f46e5") -> bytes:
    """Revenue (this week vs last week) and daily ad spend, as a PNG."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    cur = timeseries(db, client.id, start, end)
    prev = timeseries(db, client.id, start - timedelta(days=7), end - timedelta(days=7))
    labels = [date.fromisoformat(p["date"]).strftime("%a") for p in cur]
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.1), dpi=110)
    ax = axes[0]
    ax.plot(labels, [p["revenue"] or 0 for p in cur], color=color, linewidth=2.4, marker="o", label="This week")
    ax.plot(labels, [p["revenue"] or 0 for p in prev], color="#9ca3af", linewidth=1.6, linestyle="--", label="Last week")
    ax.set_title("Revenue", loc="left", fontsize=11, fontweight="bold")
    ax.legend(frameon=False, fontsize=8)
    ax2 = axes[1]
    ax2.bar(labels, [p["ad_spend"] or 0 for p in cur], color=color, alpha=0.85)
    ax2.set_title("Ad spend", loc="left", fontsize=11, fontweight="bold")
    for a in axes:
        a.spines[["top", "right"]].set_visible(False)
        a.tick_params(labelsize=8)
        a.grid(axis="y", alpha=0.25)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    plt.close(fig)
    return buf.getvalue()


# ------------------------------------------------------------------ email
def _change_color(row: dict) -> str:
    if row.get("good") is None:
        return "#6b7280"
    return "#059669" if row["good"] else "#dc2626"


def weekly_email_html(org: Organization, client: Client, report: Report, chart_cid: str | None = "chart") -> str:
    f = report.facts
    color = org.brand_color or "#4f46e5"
    logo = f'<img src="{escape(org.logo_url)}" alt="" style="max-height:36px">' if org.logo_url else \
        f'<span style="font-weight:700;font-size:18px;color:{color}">{escape(org.name)}</span>'
    bullets = "".join(f"<li style='margin:0 0 8px'>{escape(b)}</li>" for b in report.bullets)
    rows = "".join(
        f"<tr><td style='padding:6px 8px;border-bottom:1px solid #eee'>{escape(r['label'])}</td>"
        f"<td style='padding:6px 8px;border-bottom:1px solid #eee;text-align:right;font-weight:600'>{escape(r['this_week'])}</td>"
        f"<td style='padding:6px 8px;border-bottom:1px solid #eee;text-align:right;color:#6b7280'>{escape(r['last_week'])}</td>"
        f"<td style='padding:6px 8px;border-bottom:1px solid #eee;text-align:right;color:{_change_color(r)}'>{escape(r['change'])}</td></tr>"
        for r in f["kpis"]
    )
    chart = f'<img src="cid:{chart_cid}" alt="Weekly chart" style="width:100%;max-width:620px">' if chart_cid else ""
    url = f"{get_settings().app_base_url}/dashboard?client={client.id}"
    footer = escape(org.report_footer or f"Sent by {org.name}")
    return f"""<!doctype html><html><body style="margin:0;background:#f5f6f8;font-family:-apple-system,Segoe UI,Roboto,Arial,sans-serif;color:#111">
<table width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:24px 12px">
<table width="640" cellpadding="0" cellspacing="0" style="background:#fff;border-radius:12px;overflow:hidden">
<tr><td style="padding:20px 28px;border-top:4px solid {color}">{logo}</td></tr>
<tr><td style="padding:0 28px">
<h1 style="font-size:20px;margin:8px 0 4px">{escape(client.name)} — weekly report</h1>
<p style="margin:0 0 18px;color:#6b7280;font-size:13px">{f['week']['start']} to {f['week']['end']} · compared with the previous week</p>
<ul style="padding-left:18px;font-size:15px;line-height:1.5">{bullets}</ul>
{chart}
<table width="100%" style="border-collapse:collapse;font-size:13px;margin:18px 0">
<tr style="color:#6b7280;text-align:right"><th style="text-align:left;padding:6px 8px">Metric</th><th style="padding:6px 8px">This week</th><th style="padding:6px 8px">Last week</th><th style="padding:6px 8px">Change</th></tr>
{rows}</table>
<p style="margin:0 0 24px"><a href="{url}" style="background:{color};color:#fff;padding:10px 16px;border-radius:8px;text-decoration:none;font-size:14px">Open dashboard</a></p>
</td></tr>
<tr><td style="padding:14px 28px;background:#fafafa;color:#9ca3af;font-size:12px">{footer}</td></tr>
</table></td></tr></table></body></html>"""


# ------------------------------------------------------------------ PDF
def _hex(c: str):
    from reportlab.lib import colors

    try:
        return colors.HexColor(c)
    except Exception:
        return colors.HexColor("#4f46e5")


def _logo_bytes(url: str | None) -> bytes | None:
    if not url or not url.startswith(("http://", "https://")):
        return None
    try:
        r = httpx.get(url, timeout=10, follow_redirects=True)
        if r.status_code == 200 and r.headers.get("content-type", "").startswith("image/"):
            return r.content
    except httpx.HTTPError:
        log.warning("Could not fetch logo %s", url)
    return None


def weekly_pdf(db: Session, org: Organization, client: Client, report: Report) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    f = report.facts
    brand = _hex(org.brand_color or "#4f46e5")
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                            bottomMargin=16 * mm, title=f"{client.name} weekly report", author=org.name)
    ss = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=ss["Heading1"], textColor=colors.HexColor("#111111"), fontSize=18)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], textColor=brand, fontSize=12, spaceBefore=10)
    body = ParagraphStyle("b", parent=ss["BodyText"], fontSize=10.5, leading=15)
    muted = ParagraphStyle("m", parent=body, textColor=colors.HexColor("#6b7280"), fontSize=9)

    story = []
    logo = _logo_bytes(org.logo_url)
    if logo:
        img = Image(io.BytesIO(logo))
        ratio = img.imageWidth / img.imageHeight
        img.drawHeight, img.drawWidth = 12 * mm, 12 * mm * ratio
        img.hAlign = "LEFT"
        story.append(img)
    else:
        story.append(Paragraph(f"<font color='{org.brand_color}'><b>{escape(org.name)}</b></font>", body))
    story += [
        Spacer(1, 4 * mm),
        Paragraph(f"{escape(client.name)} — Weekly performance report", h1),
        Paragraph(f"{f['week']['start']} to {f['week']['end']} · compared with {f['previous_week']['start']} to "
                  f"{f['previous_week']['end']}", muted),
        Paragraph("Summary", h2),
    ]
    story += [Paragraph(f"• {escape(b)}", body) for b in report.bullets]
    story += [Spacer(1, 3 * mm),
              Image(io.BytesIO(weekly_chart_png(db, client, report.period_start, report.period_end,
                                                org.brand_color or "#4f46e5")), width=174 * mm, height=60 * mm)]

    def table(rows: list[dict]) -> Table:
        data = [["Metric", "This week", "Last week", "Change"]] + [
            [r["label"], r["this_week"], r["last_week"], r["change"]] for r in rows]
        t = Table(data, colWidths=[62 * mm, 38 * mm, 38 * mm, 34 * mm])
        style = [
            ("BACKGROUND", (0, 0), (-1, 0), brand), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTSIZE", (0, 0), (-1, -1), 9), ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f6f7f9")]),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5), ("TOPPADDING", (0, 0), (-1, -1), 5),
        ]
        for i, r in enumerate(rows, start=1):
            if r.get("good") is not None:
                style.append(("TEXTCOLOR", (3, i), (3, i), colors.HexColor("#059669" if r["good"] else "#dc2626")))
        t.setStyle(TableStyle(style))
        return t

    story += [Paragraph("Key metrics", h2), table(f["kpis"])]
    for src in f["by_source"]:
        if src["kpis"]:
            story += [Paragraph(src["label"], h2), table(src["kpis"])]
    story += [Spacer(1, 6 * mm), Paragraph(escape(org.report_footer or f"Prepared by {org.name}"), muted)]
    doc.build(story)
    return buf.getvalue()
