import type { MetadataRoute } from "next";

import { siteUrl } from "@/config/seo";
import { buildSitemap } from "@/config/sitemap";
import { getSitemapEntries } from "@/lib/api/content";

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  return buildSitemap(siteUrl(), await getSitemapEntries());
}
