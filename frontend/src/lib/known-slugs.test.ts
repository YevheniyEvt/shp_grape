import { describe, expect, it, vi } from "vitest";

import {
  createSlugIndex,
  detailRoute,
  PLACEHOLDER_SLUG,
  staticParams,
  type SitemapEntries,
} from "./known-slugs";

const entries = (slugs: Partial<Record<keyof SitemapEntries, string[]>>): SitemapEntries => ({
  varieties: (slugs.varieties ?? []).map((slug) => ({ slug, updated_at: "2026-11-23" })),
  news: (slugs.news ?? []).map((slug) => ({ slug, updated_at: "2026-11-23" })),
  articles: [],
  albums: [],
});

describe("detailRoute", () => {
  it.each([
    ["/catalog/rubin", { section: "varieties", slug: "rubin" }],
    ["/catalog/rubin/", { section: "varieties", slug: "rubin" }],
    ["/news/start", { section: "news", slug: "start" }],
    ["/articles/how-to", { section: "articles", slug: "how-to" }],
    ["/gallery/harvest", { section: "albums", slug: "harvest" }],
    ["/catalog/%D1%80", { section: "varieties", slug: "р" }],
    ["/catalog/%E0%A4%A", { section: "varieties", slug: "%E0%A4%A" }],
  ])("%s", (path, expected) => {
    expect(detailRoute(path)).toEqual(expected);
  });

  it.each(["/", "/catalog", "/gallery/all", "/contacts/x", "/catalog/a/b", "/order/success/1"])(
    "ignores %s",
    (path) => {
      expect(detailRoute(path)).toBeNull();
    },
  );
});

describe("createSlugIndex", () => {
  it("answers from a cached list and refreshes it after the TTL", async () => {
    let time = 0;
    const load = vi
      .fn()
      .mockResolvedValueOnce(entries({ varieties: ["rubin"] }))
      .mockResolvedValueOnce(entries({ varieties: ["rubin", "new"] }));
    const index = createSlugIndex(load, 1000, () => time);

    expect(await index.isKnown("varieties", "rubin")).toBe(true);
    expect(await index.isKnown("varieties", "new")).toBe(false);
    expect(await index.isKnown("news", "rubin")).toBe(false);
    expect(load).toHaveBeenCalledTimes(1);

    time = 1001;
    expect(await index.isKnown("varieties", "new")).toBe(true);
    expect(load).toHaveBeenCalledTimes(2);
  });

  it("looks again for an unknown slug, but not on every request", async () => {
    let time = 0;
    const load = vi
      .fn()
      .mockResolvedValueOnce(entries({ varieties: [] }))
      .mockResolvedValueOnce(entries({ varieties: ["fresh"] }));
    const index = createSlugIndex(load, 60_000, () => time, 5_000);

    expect(await index.isKnown("varieties", "fresh")).toBe(false);
    time = 4_999;
    expect(await index.isKnown("varieties", "fresh")).toBe(false);
    expect(load).toHaveBeenCalledTimes(1);

    time = 5_000;
    expect(await index.isKnown("varieties", "fresh")).toBe(true);
    expect(load).toHaveBeenCalledTimes(2);
  });

  it("keeps the old answer when looking again fails", async () => {
    let time = 0;
    const load = vi
      .fn()
      .mockResolvedValueOnce(entries({ varieties: ["rubin"] }))
      .mockRejectedValueOnce(new Error("down"));
    const index = createSlugIndex(load, 60_000, () => time, 5_000);

    expect(await index.isKnown("varieties", "rubin")).toBe(true);
    time = 10_000;
    expect(await index.isKnown("varieties", "missing")).toBe(false);
  });

  it("loads once for parallel requests", async () => {
    const load = vi.fn().mockResolvedValue(entries({ news: ["a"] }));
    const index = createSlugIndex(load);
    const results = await Promise.all([index.isKnown("news", "a"), index.isKnown("news", "b")]);
    expect(results).toEqual([true, false]);
    expect(load).toHaveBeenCalledTimes(1);
  });

  it("does not block pages when the API is down, and keeps a stale list", async () => {
    let time = 0;
    const load = vi
      .fn()
      .mockRejectedValueOnce(new Error("down"))
      .mockResolvedValueOnce(entries({ varieties: ["rubin"] }))
      .mockRejectedValueOnce(new Error("down"));
    const index = createSlugIndex(load, 1000, () => time);

    expect(await index.isKnown("varieties", "rubin")).toBeNull();
    expect(await index.isKnown("varieties", "rubin")).toBe(true);
    time = 5000;
    expect(await index.isKnown("varieties", "missing")).toBe(false);
  });
});

describe("staticParams", () => {
  it("lists every slug of the section after the placeholder", () => {
    expect(staticParams(entries({ varieties: ["rubin", "zoria"] }), "varieties")).toEqual([
      { slug: PLACEHOLDER_SLUG },
      { slug: "rubin" },
      { slug: "zoria" },
    ]);
  });

  it("falls back to a placeholder when the section is empty or the API is down", () => {
    expect(staticParams(entries({}), "varieties")).toEqual([{ slug: PLACEHOLDER_SLUG }]);
    expect(staticParams(null, "news")).toEqual([{ slug: PLACEHOLDER_SLUG }]);
  });
});
