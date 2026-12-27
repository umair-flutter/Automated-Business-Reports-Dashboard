"""Outbound notifications: email (Resend) and Slack webhooks.

Without RESEND_API_KEY, emails are written to OUTBOX_DIR as .html files so the
whole flow can be demoed and tested offline.
"""
from __future__ import annotations

import base64
import logging
import re
from datetime import datetime
from pathlib import Path

import httpx

from app.config import get_settings

log = logging.getLogger(__name__)


def send_email(
    to: list[str],
    subject: str,
    html: str,
    attachments: list[dict] | None = None,
) -> str:
    """attachments: [{"filename", "content": bytes, "content_id"?: str}]. Returns a delivery id/path."""
    to = [t for t in to if t]
    if not to:
        log.info("No recipients for %r — skipped", subject)
        return "skipped:no-recipients"
    s = get_settings()
    if not s.resend_api_key:
        return _write_outbox(to, subject, html, attachments or [])
    payload: dict = {"from": s.email_from, "to": to, "subject": subject, "html": html}
    if attachments:
        payload["attachments"] = [
            {
                "filename": a["filename"],
                "content": base64.b64encode(a["content"]).decode(),
                **({"content_id": a["content_id"]} if a.get("content_id") else {}),
            }
            for a in attachments
        ]
    resp = httpx.post(
        "https://api.resend.com/emails",
        headers={"Authorization": f"Bearer {s.resend_api_key}"},
        json=payload,
        timeout=30,
    )
    if resp.status_code >= 400:
        raise RuntimeError(f"Resend error {resp.status_code}: {resp.text[:300]}")
    return resp.json().get("id", "sent")


def _write_outbox(to: list[str], subject: str, html: str, attachments: list[dict]) -> str:
    out = Path(get_settings().outbox_dir)
    out.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    slug = re.sub(r"[^a-z0-9]+", "-", subject.lower()).strip("-")[:60]
    # Inline images: swap cid: references for data URIs so the file previews correctly.
    for a in attachments:
        if a.get("content_id"):
            data = base64.b64encode(a["content"]).decode()
            html = html.replace(f"cid:{a['content_id']}", f"data:image/png;base64,{data}")
        else:
            (out / f"{stamp}-{a['filename']}").write_bytes(a["content"])
    path = out / f"{stamp}-{slug}.html"
    path.write_text(f"<!-- To: {', '.join(to)} | Subject: {subject} -->\n{html}", encoding="utf-8")
    log.info("Email written to outbox: %s", path)
    return str(path)


def send_slack(webhook_url: str | None, text: str, blocks: list | None = None) -> bool:
    if not webhook_url:
        return False
    resp = httpx.post(webhook_url, json={"text": text, **({"blocks": blocks} if blocks else {})}, timeout=15)
    if resp.status_code >= 400:
        raise RuntimeError(f"Slack error {resp.status_code}: {resp.text[:200]}")
    return True
