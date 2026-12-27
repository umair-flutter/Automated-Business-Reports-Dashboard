"""Connector registry. Add a new source by writing a module and registering it here."""
from app.connectors.base import Connector, ConnectorContext, ConnectorError, MetricValue
from app.connectors.ga4 import GA4Connector
from app.connectors.google_ads import GoogleAdsConnector
from app.connectors.meta_ads import MetaAdsConnector
from app.connectors.shopify import ShopifyConnector
from app.connectors.stripe import StripeConnector

REGISTRY: dict[str, Connector] = {
    c.source: c
    for c in (StripeConnector(), ShopifyConnector(), GA4Connector(), MetaAdsConnector(), GoogleAdsConnector())
}


def get_connector(source: str) -> Connector:
    try:
        return REGISTRY[source]
    except KeyError as exc:
        raise ConnectorError(f"Unknown source '{source}'") from exc


__all__ = ["REGISTRY", "get_connector", "ConnectorContext", "ConnectorError", "MetricValue"]
