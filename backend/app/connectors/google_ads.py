"""Google Ads connector (REST searchStream with GAQL)."""
from datetime import date

from app.config import get_settings
from app.connectors.base import ConnectorContext, ConnectorError, MetricValue, request_with_retry


def _access_token(refresh_token: str, client_id: str, client_secret: str) -> str:
    resp = request_with_retry(
        "POST", "https://oauth2.googleapis.com/token",
        data={
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
            "client_id": client_id,
            "client_secret": client_secret,
        },
    )
    return resp.json()["access_token"]


class GoogleAdsConnector:
    source = "google_ads"
    label = "Google Ads"
    credential_fields = [
        {"key": "customer_id", "label": "Customer ID (123-456-7890)", "secret": False, "where": "config"},
        {"key": "login_customer_id", "label": "Manager (MCC) ID, if any", "secret": False, "where": "config",
         "optional": True},
        {"key": "refresh_token", "label": "OAuth refresh token", "secret": True, "where": "credentials"},
    ]
    metrics = ["ad_spend", "impressions", "clicks", "ad_purchases", "ad_purchase_value"]

    def fetch(self, ctx: ConnectorContext, day: date) -> list[MetricValue]:
        s = get_settings()
        ctx.require("refresh_token")
        ctx.require("customer_id", where="config")
        client_id = ctx.credentials.get("client_id") or s.google_oauth_client_id
        client_secret = ctx.credentials.get("client_secret") or s.google_oauth_client_secret
        dev_token = ctx.credentials.get("developer_token") or s.google_ads_developer_token
        if not (client_id and client_secret and dev_token):
            raise ConnectorError("Google Ads needs GOOGLE_OAUTH_CLIENT_ID/SECRET and GOOGLE_ADS_DEVELOPER_TOKEN")
        token = _access_token(ctx.credentials["refresh_token"], client_id, client_secret)
        cid = str(ctx.config["customer_id"]).replace("-", "")
        headers = {"Authorization": f"Bearer {token}", "developer-token": dev_token}
        if ctx.config.get("login_customer_id"):
            headers["login-customer-id"] = str(ctx.config["login_customer_id"]).replace("-", "")
        query = (
            "SELECT metrics.cost_micros, metrics.impressions, metrics.clicks, "
            "metrics.conversions, metrics.conversions_value "
            f"FROM customer WHERE segments.date = '{day.isoformat()}'"
        )
        resp = request_with_retry(
            "POST",
            f"https://googleads.googleapis.com/{s.google_ads_api_version}/customers/{cid}/googleAds:searchStream",
            headers=headers, json={"query": query},
        )
        cost = impressions = clicks = conv = conv_value = 0.0
        for chunk in resp.json():
            for row in chunk.get("results", []):
                m = row.get("metrics", {})
                cost += int(m.get("costMicros", 0)) / 1_000_000
                impressions += float(m.get("impressions", 0))
                clicks += float(m.get("clicks", 0))
                conv += float(m.get("conversions", 0))
                conv_value += float(m.get("conversionsValue", 0))
        return [
            MetricValue("ad_spend", round(cost, 2)),
            MetricValue("impressions", impressions),
            MetricValue("clicks", clicks),
            MetricValue("ad_purchases", conv),
            MetricValue("ad_purchase_value", round(conv_value, 2)),
        ]
