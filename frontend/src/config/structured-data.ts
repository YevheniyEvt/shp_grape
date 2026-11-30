/**
 * schema.org structured data (JSON-LD) for search results: the business, varieties as
 * products with offers, articles and breadcrumbs. Pure builders; `<JsonLd>` renders them.
 */

import type { components } from "@/types/api";

type Schemas = components["schemas"];
type Thing = Record<string, unknown>;

/** Turn a site path into an absolute URL. */
export type Absolute = (path: string) => string;

export function localBusiness(settings: Schemas["SiteSettings"], name: string, url: string): Thing {
  const sameAs = Object.values(settings.social ?? {}).filter(Boolean);
  return {
    "@context": "https://schema.org",
    "@type": "LocalBusiness",
    name,
    url,
    ...(settings.tagline && { description: settings.tagline }),
    ...(settings.phones.length && { telephone: settings.phones[0] }),
    ...(settings.email && { email: settings.email }),
    ...(settings.address && { address: settings.address }),
    ...(settings.map && {
      geo: {
        "@type": "GeoCoordinates",
        latitude: settings.map.latitude,
        longitude: settings.map.longitude,
      },
    }),
    ...(sameAs.length && { sameAs }),
  };
}

type Offerable = Pick<
  Schemas["VarietyDetail"],
  | "name"
  | "main_photo"
  | "photos"
  | "cutting_price"
  | "cutting_available"
  | "sapling_price"
  | "sapling_available"
>;

/** A variety as a `Product` with one `Offer` per priced kind (cutting, sapling). */
export function varietyProduct(
  variety: Offerable,
  url: string,
  description: string,
  labels: { cutting: string; sapling: string },
): Thing {
  const offers = (
    [
      ["cutting", variety.cutting_price, variety.cutting_available],
      ["sapling", variety.sapling_price, variety.sapling_available],
    ] as const
  )
    .filter(([, price]) => typeof price === "number")
    .map(([kind, price, available]) => ({
      "@type": "Offer",
      name: labels[kind],
      price,
      priceCurrency: "UAH",
      availability: available ? "https://schema.org/InStock" : "https://schema.org/OutOfStock",
      url,
    }));
  const images = (variety.photos?.length ? variety.photos : [variety.main_photo])
    .filter((photo) => photo)
    .map((photo) => photo!.large);
  return {
    "@context": "https://schema.org",
    "@type": "Product",
    name: variety.name,
    url,
    ...(description && { description }),
    ...(images.length && { image: images }),
    ...(offers.length && { offers }),
  };
}

export function article(
  item: { title: string; published_at?: string; author?: string; cover?: { large: string } | null },
  url: string,
  kind: "news" | "articles",
): Thing {
  return {
    "@context": "https://schema.org",
    "@type": kind === "news" ? "NewsArticle" : "Article",
    headline: item.title,
    mainEntityOfPage: url,
    ...(item.published_at && { datePublished: item.published_at }),
    ...(item.author && { author: { "@type": "Person", name: item.author } }),
    ...(item.cover && { image: [item.cover.large] }),
  };
}

/** Breadcrumbs from `[name, absolute URL]` pairs, the last one being the current page. */
export function breadcrumbs(items: [string, string][]): Thing {
  return {
    "@context": "https://schema.org",
    "@type": "BreadcrumbList",
    itemListElement: items.map(([name, item], index) => ({
      "@type": "ListItem",
      position: index + 1,
      name,
      item,
    })),
  };
}

/** JSON for a `<script type="application/ld+json">`, safe against `</script>` in the data. */
export function serializeJsonLd(data: Thing | Thing[]): string {
  return JSON.stringify(data).replace(/</g, "\\u003c");
}
