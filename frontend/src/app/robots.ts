import type { MetadataRoute } from "next";

import { indexingEnabled, siteUrl } from "@/config/seo";

/** The demo is closed to search engines until `NEXT_PUBLIC_SITE_INDEXING=true` at launch. */
export default function robots(): MetadataRoute.Robots {
  if (!indexingEnabled()) return { rules: { userAgent: "*", disallow: "/" } };
  return {
    rules: {
      userAgent: "*",
      allow: "/",
      disallow: ["/cart", "/checkout", "/order/", "/en/cart", "/en/checkout", "/en/order/"],
    },
    sitemap: `${siteUrl()}/sitemap.xml`,
  };
}
