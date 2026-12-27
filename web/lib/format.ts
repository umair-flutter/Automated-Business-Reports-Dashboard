import type { Fmt } from "./api";

export function fmt(value: number | null | undefined, format: Fmt, currency = "USD", compact = false): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  switch (format) {
    case "currency":
      return new Intl.NumberFormat(undefined, {
        style: "currency", currency, notation: compact ? "compact" : "standard",
        maximumFractionDigits: compact ? 1 : 2,
      }).format(value);
    case "percent":
      return `${value.toFixed(2)}%`;
    case "ratio":
      return `${value.toFixed(2)}x`;
    default:
      return new Intl.NumberFormat(undefined, { notation: compact ? "compact" : "standard", maximumFractionDigits: 1 }).format(value);
  }
}

export function pct(v: number | null | undefined): string {
  if (v === null || v === undefined) return "—";
  return `${v >= 0 ? "+" : "−"}${Math.abs(v).toFixed(1)}%`;
}

export const SOURCE_LABELS: Record<string, string> = {
  stripe: "Stripe", shopify: "Shopify", ga4: "Google Analytics", meta_ads: "Meta Ads", google_ads: "Google Ads", all: "All sources",
};

export const SOURCE_COLORS: Record<string, string> = {
  // Fixed categorical slots (validated palette) — colour follows the source, never its rank.
  stripe: "#2a78d6", meta_ads: "#eb6834", google_ads: "#1baf7a", ga4: "#eda100", shopify: "#e87ba4",
};

export function iso(d: Date): string {
  const z = new Date(d.getTime() - d.getTimezoneOffset() * 60000);
  return z.toISOString().slice(0, 10);
}

export function timeAgo(s: string | null): string {
  if (!s) return "never";
  const diff = (Date.now() - new Date(s).getTime()) / 1000;
  if (diff < 60) return "just now";
  if (diff < 3600) return `${Math.floor(diff / 60)}m ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)}h ago`;
  return `${Math.floor(diff / 86400)}d ago`;
}
