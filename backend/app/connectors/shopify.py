"""Shopify connector (Admin GraphQL API): revenue, orders, refunds."""
from datetime import date

from app.config import get_settings
from app.connectors.base import ConnectorContext, ConnectorError, MetricValue, request_with_retry

QUERY = """
query Orders($cursor: String, $q: String!) {
  orders(first: 250, after: $cursor, query: $q) {
    pageInfo { hasNextPage endCursor }
    nodes {
      test
      cancelledAt
      totalPriceSet { shopMoney { amount currencyCode } }
      totalRefundedSet { shopMoney { amount } }
    }
  }
}
"""


class ShopifyConnector:
    source = "shopify"
    label = "Shopify"
    credential_fields = [
        {"key": "shop_domain", "label": "Shop domain (yourstore.myshopify.com)", "secret": False, "where": "config"},
        {"key": "access_token", "label": "Admin API access token", "secret": True, "where": "credentials"},
    ]
    metrics = ["revenue", "orders", "refunds"]

    def fetch(self, ctx: ConnectorContext, day: date) -> list[MetricValue]:
        ctx.require("access_token")
        ctx.require("shop_domain", where="config")
        shop = ctx.config["shop_domain"].replace("https://", "").strip("/")
        url = f"https://{shop}/admin/api/{get_settings().shopify_api_version}/graphql.json"
        start, end = ctx.day_bounds_utc(day)
        q = f"created_at:>='{start.isoformat()}' AND created_at:<'{end.isoformat()}'"
        revenue = refunds = 0.0
        orders = 0
        cursor = None
        while True:
            resp = request_with_retry(
                "POST", url,
                headers={"X-Shopify-Access-Token": ctx.credentials["access_token"]},
                json={"query": QUERY, "variables": {"cursor": cursor, "q": q}},
            )
            body = resp.json()
            if body.get("errors"):
                raise ConnectorError(f"Shopify GraphQL error: {body['errors']}")
            data = body["data"]["orders"]
            for o in data["nodes"]:
                if o.get("test") or o.get("cancelledAt"):
                    continue
                money = o["totalPriceSet"]["shopMoney"]
                if money["currencyCode"] != ctx.currency.upper():
                    raise ConnectorError(f"Shop currency {money['currencyCode']} != client currency {ctx.currency}")
                revenue += float(money["amount"])
                refunds += float(o["totalRefundedSet"]["shopMoney"]["amount"])
                orders += 1
            if not data["pageInfo"]["hasNextPage"]:
                break
            cursor = data["pageInfo"]["endCursor"]
        return [
            MetricValue("revenue", round(revenue, 2)),
            MetricValue("orders", orders),
            MetricValue("refunds", round(refunds, 2)),
        ]
