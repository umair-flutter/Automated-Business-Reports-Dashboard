import "./globals.css";
import type { Metadata } from "next";
import { PRODUCT_NAME } from "@/lib/brand";

export const metadata: Metadata = {
  title: { default: `${PRODUCT_NAME} · Automated business reports`, template: `%s · ${PRODUCT_NAME}` },
  description: "Stripe, Shopify, GA4, Meta and Google Ads in one dashboard, with AI-written weekly reports and anomaly alerts. White-label ready for agencies.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
