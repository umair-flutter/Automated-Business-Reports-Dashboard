"""Google Analytics 4 connector (GA4 Data API, service-account auth)."""
import json
from datetime import date

from app.connectors.base import ConnectorContext, ConnectorError, MetricValue, request_with_retry

GA4_METRICS = {
    "sessions": "sessions",
    "totalUsers": "users",
    "newUsers": "new_users",
    "keyEvents": "conversions",  # GA4 renamed "conversions" to "key events" in 2024
    "ecommercePurchases": "ga_purchases",
}


def _access_token(service_account_json: str) -> str:
    from google.auth.transport.requests import Request
    from google.oauth2 import service_account

    try:
        info = json.loads(service_account_json)
    except json.JSONDecodeError as exc:
        raise ConnectorError("Service account JSON is not valid JSON") from exc
    creds = service_account.Credentials.from_service_account_info(
        info, scopes=["https://www.googleapis.com/auth/analytics.readonly"]
    )
    creds.refresh(Request())
    return creds.token


class GA4Connector:
    source = "ga4"
    label = "Google Analytics 4"
    credential_fields = [
        {"key": "property_id", "label": "GA4 property ID (numbers only)", "secret": False, "where": "config"},
        {"key": "service_account_json", "label": "Service account JSON (add its email as Viewer in GA4)",
         "secret": True, "where": "credentials", "multiline": True},
    ]
    metrics = list(GA4_METRICS.values())

    def fetch(self, ctx: ConnectorContext, day: date) -> list[MetricValue]:
        ctx.require("service_account_json")
        ctx.require("property_id", where="config")
        token = _access_token(ctx.credentials["service_account_json"])
        prop = str(ctx.config["property_id"]).replace("properties/", "")
        resp = request_with_retry(
            "POST", f"https://analyticsdata.googleapis.com/v1beta/properties/{prop}:runReport",
            headers={"Authorization": f"Bearer {token}"},
            json={
                # GA4 reports in the property's own timezone
                "dateRanges": [{"startDate": day.isoformat(), "endDate": day.isoformat()}],
                "metrics": [{"name": m} for m in GA4_METRICS],
            },
        )
        body = resp.json()
        headers = [h["name"] for h in body.get("metricHeaders", [])]
        rows = body.get("rows") or []
        values = [v["value"] for v in rows[0]["metricValues"]] if rows else ["0"] * len(headers)
        out = []
        for name, raw in zip(headers, values):
            out.append(MetricValue(GA4_METRICS[name], float(raw or 0)))
        return out
