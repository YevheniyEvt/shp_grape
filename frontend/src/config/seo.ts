/**
 * SEO helpers: the public site URL, canonical and `hreflang` alternates, and which catalog
 * filter pages are worth indexing.
 */

import type { Metadata } from "next";

import { defaultLocale, localizePath, locales, type Locale } from "@/i18n/config";
import {
  DICTIONARY_FILTERS,
  RANGE_FILTERS,
  toSearchParams,
  type CatalogQuery,
} from "@/lib/catalog-query";

const DEFAULT_SITE_URL = "http://localhost:3000";

/** Public origin of the site without a trailing slash (`NEXT_PUBLIC_SITE_URL`). */
export function siteUrl(): string {
  return (process.env.NEXT_PUBLIC_SITE_URL || DEFAULT_SITE_URL).replace(/\/+$/, "");
}

/** Search engines may index the site only when explicitly enabled (the demo stays hidden). */
export function indexingEnabled(): boolean {
  return process.env.NEXT_PUBLIC_SITE_INDEXING === "true";
}

/** Localized URLs of `path` in every language, plus `x-default` (the default language). */
export function languageAlternates(path: string, search = ""): Record<string, string> {
  const suffix = search ? `?${search}` : "";
  return {
    ...Object.fromEntries(locales.map((locale) => [locale, localizePath(path, locale) + suffix])),
    "x-default": localizePath(path, defaultLocale) + suffix,
  };
}

/** `alternates` for page metadata: the canonical URL in `locale` and its translations. */
export function pageAlternates(
  path: string,
  locale: Locale,
  search = "",
): NonNullable<Metadata["alternates"]> {
  const suffix = search ? `?${search}` : "";
  return {
    canonical: localizePath(path, locale) + suffix,
    languages: languageAlternates(path, search),
  };
}

/**
 * Catalog pages search engines should index: the plain list, a letter, one product kind (the
 * grapes for sale) or one value of one reference list (each with pagination). Search, ranges, sorting, "in stock" and combinations
 * get `noindex` and point their canonical URL to the plain catalog.
 */
export function catalogIndexing(query: CatalogQuery): { index: boolean; search: string } {
  const dictionaryValues = DICTIONARY_FILTERS.flatMap((name) => query.dictionaries[name]);
  const hasRange = RANGE_FILTERS.some(
    (name) => query.ranges[name].min !== undefined || query.ranges[name].max !== undefined,
  );
  const narrowing = (query.letter ? 1 : 0) + (query.kind ? 1 : 0) + dictionaryValues.length;
  const index = !query.search && !query.ordering && !query.inStock && !hasRange && narrowing <= 1;
  if (!index) return { index, search: "" };
  return { index, search: toSearchParams(query).toString() };
}
