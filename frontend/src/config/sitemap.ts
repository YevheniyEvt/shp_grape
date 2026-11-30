/** Entries of `sitemap.xml`: static pages and every public detail page, in all languages. */

import type { MetadataRoute } from "next";

import { localizePath, locales } from "@/i18n/config";
import type { Section, SitemapEntries } from "@/lib/known-slugs";

import { languageAlternates } from "./seo";

export const STATIC_PAGES = [
  "/",
  "/catalog",
  "/news",
  "/articles",
  "/links",
  "/about",
  "/gallery",
  "/gallery/all",
  "/contacts",
  "/preorder",
] as const;

const SECTION_PATHS: Record<Section, string> = {
  varieties: "/catalog",
  news: "/news",
  articles: "/articles",
  albums: "/gallery",
};

export function buildSitemap(base: string, entries: SitemapEntries | null): MetadataRoute.Sitemap {
  const absolute = (path: string) => `${base}${path}`;
  const page = (path: string, lastModified?: string): MetadataRoute.Sitemap =>
    locales.map((locale) => ({
      url: absolute(localizePath(path, locale)),
      ...(lastModified && { lastModified }),
      alternates: {
        languages: Object.fromEntries(
          Object.entries(languageAlternates(path)).map(([lang, href]) => [lang, absolute(href)]),
        ),
      },
    }));

  const details = entries
    ? (Object.keys(SECTION_PATHS) as Section[]).flatMap((section) =>
        entries[section].flatMap((entry) =>
          page(`${SECTION_PATHS[section]}/${entry.slug}`, entry.updated_at),
        ),
      )
    : [];
  return [...STATIC_PAGES.flatMap((path) => page(path)), ...details];
}
