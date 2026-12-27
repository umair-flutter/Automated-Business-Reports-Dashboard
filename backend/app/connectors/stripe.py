"""Stripe connector: gross revenue, orders, refunds from balance transactions.

Balance transactions are used (not charges) because they are reported in the
account's settlement currency, so multi-currency stores add up correctly.
"""
from datetime import date

from app.connectors.base import ConnectorContext, ConnectorError, MetricValue, request_with_retry

ZERO_DECIMAL = {"bif", "clp", "djf", "gnf", "jpy", "kmf", "krw", "mga", "pyg", "rwf",
                "ugx", "vnd", "vuv", "xaf", "xof", "xpf"}


class StripeConnector:
    source = "stripe"
    label = "Stripe"
    credential_fields = [
        {"key": "api_key", "label": "Restricted API key (read-only)", "secret": True, "where": "credentials"},
    ]
    metrics = ["revenue", "orders", "refunds", "refund_count", "fees"]

    def fetch(self, ctx: ConnectorContext, day: date) -> list[MetricValue]:
        ctx.require("api_key")
        start, end = ctx.day_bounds_utc(day)
        params = {
            "created[gte]": int(start.timestamp()),
            "created[lt]": int(end.timestamp()),
            "limit": 100,
        }
        revenue = refunds = fees = 0
        orders = refund_count = 0
        currency = None
        starting_after = None
        while True:
            if starting_after:
                params["starting_after"] = starting_after
            resp = request_with_retry(
                "GET", "https://api.stripe.com/v1/balance_transactions",
                params=params, auth=(ctx.credentials["api_key"], ""),
            )
            body = resp.json()
            for tx in body.get("data", []):
                currency = tx.get("currency", currency)
                kind = tx.get("type")
                if kind in ("charge", "payment"):
                    revenue += tx["amount"]
                    fees += tx.get("fee", 0)
                    orders += 1
                elif kind in ("refund", "payment_refund"):
                    refunds += abs(tx["amount"])
                    refund_count += 1
            if not body.get("has_more"):
                break
            starting_after = body["data"][-1]["id"]

        divisor = 1 if (currency or "usd").lower() in ZERO_DECIMAL else 100
        if currency and currency.upper() != ctx.currency.upper():
            raise ConnectorError(
                f"Stripe settles in {currency.upper()} but client currency is {ctx.currency}. "
                "Update the client currency so totals are not mixed."
            )
        return [
            MetricValue("revenue", revenue / divisor),
            MetricValue("orders", orders),
            MetricValue("refunds", refunds / divisor),
            MetricValue("refund_count", refund_count),
            MetricValue("fees", fees / divisor),
        ]
