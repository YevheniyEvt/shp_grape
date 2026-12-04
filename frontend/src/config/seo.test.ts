import { afterEach, describe, expect, it, vi } from "vitest";

import { emptyQuery, parseCatalogQuery } from "@/lib/catalog-query";

import {
  catalogIndexing,
  indexingEnabled,
  languageAlternates,
  pageAlternates,
  siteUrl,
} from "./seo";
import { buildSitemap, STATIC_PAGES } from "./sitemap";

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("site settings from the environment", () => {
  it("uses the public URL without a trailing slash", () => {
    vi.stubEnv("NEXT_PUBLIC_SITE_URL", "https://vineyard.example/");
    expect(siteUrl()).toBe("https://vineyard.example");
    vi.stubEnv("NEXT_PUBLIC_SITE_URL", "");
    expect(siteUrl()).toBe("http://localhost:3000");
  });

  it("keeps indexing off unless enabled", () => {
    vi.stubEnv("NEXT_PUBLIC_SITE_INDEXING", "");
    expect(indexingEnabled()).toBe(false);
    vi.stubEnv("NEXT_PUBLIC_SITE_INDEXING", "true");
    expect(indexingEnabled()).toBe(true);
  });
});

describe("alternates", () => {
  it("link every language and x-default", () => {
    expect(languageAlternates("/catalog")).toEqual({
      uk: "/catalog",
      en: "/en/catalog",
      "x-default": "/catalog",
    });
    expect(languageAlternates("/")).toEqual({ uk: "/", en: "/en", "x-default": "/" });
  });

  it("set the canonical URL in the page language, with the query", () => {
    expect(pageAlternates("/catalog", "en", "letter=A")).toEqual({
      canonical: "/en/catalog?letter=A",
      languages: {
        uk: "/catalog?letter=A",
        en: "/en/catalog?letter=A",
        "x-default": "/catalog?letter=A",
      },
    });
  });
});

describe("catalogIndexing", () => {
  it.each([
    [{}, true, ""],
    [{ page: "2" }, true, "page=2"],
    [{ letter: "Р" }, true, `letter=${encodeURIComponent("Р")}`],
    [{ ripening: "rannii", page: "3" }, true, "ripening=rannii&page=3"],
    [{ ripening: ["rannii", "serednii"] }, false, ""],
    [{ letter: "Р", ripening: "rannii" }, false, ""],
    [{ search: "рубін" }, false, ""],
    [{ ordering: "-views_count" }, false, ""],
    [{ in_stock: "true" }, false, ""],
    [{ kind: "grapes" }, true, "kind=grapes"],
    [{ kind: "grapes", ripening: "rannii" }, false, ""],
    [{ bunch_weight_min: "0.5" }, false, ""],
  ])("%j → index %s", (params, index, search) => {
    expect(catalogIndexing(parseCatalogQuery(params))).toEqual({ index, search });
  });

  it("indexes the empty query", () => {
    expect(catalogIndexing(emptyQuery()).index).toBe(true);
  });
});

describe("buildSitemap", () => {
  it("lists static and detail pages in both languages with alternates", () => {
    const sitemap = buildSitemap("https://v.example", {
      varieties: [{ slug: "rubin", updated_at: "2026-11-20T10:00:00+02:00" }],
      news: [],
      articles: [{ slug: "how-to", updated_at: "2026-11-21T10:00:00+02:00" }],
      albums: [],
    });

    expect(sitemap).toHaveLength((STATIC_PAGES.length + 2) * 2);
    expect(sitemap[0]).toEqual({
      url: "https://v.example/",
      alternates: {
        languages: {
          uk: "https://v.example/",
          en: "https://v.example/en",
          "x-default": "https://v.example/",
        },
      },
    });
    expect(sitemap.map((entry) => entry.url)).toContain("https://v.example/en/catalog/rubin");
    expect(sitemap.find((entry) => entry.url.endsWith("/articles/how-to"))).toMatchObject({
      lastModified: "2026-11-21T10:00:00+02:00",
    });
  });

  it("keeps the static pages when the API is unavailable", () => {
    expect(buildSitemap("https://v.example", null)).toHaveLength(STATIC_PAGES.length * 2);
  });
});
