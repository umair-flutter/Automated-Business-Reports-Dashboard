"""Meta (Facebook/Instagram) Ads connector via the Marketing API Insights endpoint."""
import json
from datetime import date

from app.config import get_settings
from app.connectors.base import ConnectorContext, MetricValue, request_with_retry

# Preference order: the first action type present wins, so purchases aren't double counted.
PURCHASE_TYPES = ["omni_purchase", "purchase", "offsite_conversion.fb_pixel_purchase"]


def _pick(actions: list[dict] | None) -> float:
    by_type = {a["action_type"]: float(a.get("value", 0)) for a in actions or []}
    for t in PURCHASE_TYPES:
        if t in by_type:
            return by_type[t]
    return 0.0


class MetaAdsConnector:
    source = "meta_ads"
    label = "Meta Ads"
    credential_fields = [
        {"key": "ad_account_id", "label": "Ad account ID (act_...)", "secret": False, "where": "config"},
        {"key": "access_token", "label": "System-user access token (ads_read)", "secret": True, "where": "credentials"},
    ]
    metrics = ["ad_spend", "impressions", "clicks", "ad_purchases", "ad_purchase_value"]

    def fetch(self, ctx: ConnectorContext, day: date) -> list[MetricValue]:
        ctx.require("access_token")
        ctx.require("ad_account_id", where="config")
        acct = str(ctx.config["ad_account_id"])
        acct = acct if acct.startswith("act_") else f"act_{acct}"
        resp = request_with_retry(
            "GET", f"https://graph.facebook.com/{get_settings().meta_api_version}/{acct}/insights",
            params={
                "access_token": ctx.credentials["access_token"],
                "level": "account",
                "fields": "spend,impressions,clicks,actions,action_values",
                "time_range": json.dumps({"since": day.isoformat(), "until": day.isoformat()}),
            },
        )
        rows = resp.json().get("data", [])
        r = rows[0] if rows else {}
        return [
            MetricValue("ad_spend", float(r.get("spend", 0) or 0)),
            MetricValue("impressions", float(r.get("impressions", 0) or 0)),
            MetricValue("clicks", float(r.get("clicks", 0) or 0)),
            MetricValue("ad_purchases", _pick(r.get("actions"))),
            MetricValue("ad_purchase_value", _pick(r.get("action_values"))),
        ]
