/**
 * Which detail pages exist, so the proxy can answer unknown slugs with a real HTTP 404.
 *
 * Pages render inside `<Suspense>` (Cache Components), so a `notFound()` there keeps the
 * streamed `200`. The proxy runs before rendering: it checks the slug against the list from
 * `/api/content/sitemap/` (kept in memory for a minute) and rewrites unknown ones to a
 * not-found page. When the API cannot be reached, nothing is blocked.
 */

/** Any path the `[...rest]` catch-all renders as the localized 404 page (with HTTP 404). */
export const MISSING_PATH = "/__missing__";

export const SECTIONS = ["varieties", "news", "articles", "albums"] as const;
export type Section = (typeof SECTIONS)[number];

export type SitemapEntry = { slug: string; updated_at: string };
export type SitemapEntries = Record<Section, SitemapEntry[]>;

const PREFIXES: Record<string, Section> = {
  catalog: "varieties",
  news: "news",
  articles: "articles",
  gallery: "albums",
};

/** Static pages that share a prefix with detail pages. */
const RESERVED: Partial<Record<Section, string[]>> = { albums: ["all"] };

/** The section and slug of a detail page path without the locale (`/catalog/rubin`), or null. */
export function detailRoute(path: string): { section: Section; slug: string } | null {
  const match = /^\/([^/]+)\/([^/]+)\/?$/.exec(path);
  if (!match) return null;
  const section = PREFIXES[match[1]];
  if (!section) return null;
  let slug: string;
  try {
    slug = decodeURIComponent(match[2]);
  } catch {
    return { section, slug: match[2] };
  }
  if (RESERVED[section]?.includes(slug)) return null;
  return { section, slug };
}

type Index = Record<Section, Set<string>>;

/**
 * A memoised lookup of existing slugs. The list is kept for `ttlMs`; an unknown slug reloads it
 * at most once in `recheckMs`, so new pages open soon after they are published.
 *
 * `isKnown` returns true/false, or null when the list could not be loaded (then the page
 * renders as usual and handles a missing object itself).
 */
export function createSlugIndex(
  load: () => Promise<SitemapEntries>,
  ttlMs = 60_000,
  now: () => number = Date.now,
  recheckMs = 5_000,
) {
  let cached: { index: Index; expires: number } | null = null;
  let pending: Promise<Index | null> | null = null;
  let loadedAt = -Infinity;

  async function refresh(): Promise<Index | null> {
    loadedAt = now();
    try {
      const entries = await load();
      const index = Object.fromEntries(
        SECTIONS.map((section) => [section, new Set(entries[section].map((e) => e.slug))]),
      ) as Index;
      cached = { index, expires: now() + ttlMs };
      return index;
    } catch {
      return null;
    } finally {
      pending = null;
    }
  }

  return {
    async isKnown(section: Section, slug: string): Promise<boolean | null> {
      let index = cached && cached.expires > now() ? cached.index : null;
      if (!index) {
        pending ??= refresh();
        // A stale list is still better than nothing while the API is unavailable.
        index = (await pending) ?? cached?.index ?? null;
      }
      if (!index) return null;
      if (index[section].has(slug)) return true;
      // Perhaps the page was published a moment ago: look again, but not on every request.
      if (loadedAt + recheckMs > now()) return false;
      pending ??= refresh();
      return ((await pending) ?? index)[section].has(slug);
    },
  };
}

/**
 * The first param of every list. Next.js prerenders the fallback shell together with the first
 * param and keeps its cached data in the shell, where `revalidateTag` does not reach: a real
 * first page would show build-time data right after a change. It also keeps the list non-empty
 * when the API is unreachable at build time (Cache Components reject an empty list).
 */
export const PLACEHOLDER_SLUG = "__placeholder__";

/**
 * `generateStaticParams` for a detail page: every slug of the section, so the page is
 * prerendered with its content in the static shell (the LCP photo is in the HTML, not in a
 * streamed `<Suspense>` chunk). Slugs added later are rendered on the first request.
 */
export function staticParams(entries: SitemapEntries | null, section: Section): { slug: string }[] {
  const slugs = entries?.[section].map(({ slug }) => ({ slug })) ?? [];
  return [{ slug: PLACEHOLDER_SLUG }, ...slugs];
}
