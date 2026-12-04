import { describe, expect, it } from "vitest";

import { makeOffer, makePhoto, makeVarietyDetail } from "@/components/catalog/test-utils";
import { DEFAULT_SITE_SETTINGS } from "@/lib/api/content";

import {
  article,
  breadcrumbs,
  localBusiness,
  serializeJsonLd,
  varietyProduct,
} from "./structured-data";

const labels = { cutting: "Cutting", sapling: "Sapling", grapes: "Grapes" };

describe("localBusiness", () => {
  it("includes only the known contacts", () => {
    expect(localBusiness(DEFAULT_SITE_SETTINGS, "Vineyard", "https://v.example/")).toEqual({
      "@context": "https://schema.org",
      "@type": "LocalBusiness",
      name: "Vineyard",
      url: "https://v.example/",
    });
  });

  it("adds phones, email, address, coordinates and social links", () => {
    const data = localBusiness(
      {
        ...DEFAULT_SITE_SETTINGS,
        tagline: "Cuttings",
        phones: ["+380 00 000 00 00", "+380 00 000 00 01"],
        email: "info@example.com",
        address: "Demo village",
        map: { latitude: 49, longitude: 31.4 },
        social: { ...DEFAULT_SITE_SETTINGS.social, facebook: "https://facebook.com/x" },
      },
      "Vineyard",
      "https://v.example/",
    );
    expect(data).toMatchObject({
      description: "Cuttings",
      telephone: "+380 00 000 00 00",
      email: "info@example.com",
      address: "Demo village",
      geo: { "@type": "GeoCoordinates", latitude: 49, longitude: 31.4 },
      sameAs: ["https://facebook.com/x"],
    });
  });
});

describe("varietyProduct", () => {
  it("lists an offer per product with availability and unit", () => {
    const data = varietyProduct(
      makeVarietyDetail({
        products: [
          makeOffer({ price: 30 }),
          makeOffer({ kind: "sapling", price: 120, orderable: false, reason: "out_of_stock" }),
          makeOffer({ kind: "grapes", price: 85 }),
        ],
      }),
      "https://v.example/catalog/x",
      "Description",
      labels,
    );
    expect(data).toMatchObject({
      "@type": "Product",
      name: "Ранковий Аметист",
      description: "Description",
      image: ["http://api/media/large.webp", "http://api/media/large.webp"],
      offers: [
        {
          name: "Cutting",
          price: 30,
          priceCurrency: "UAH",
          availability: "https://schema.org/InStock",
        },
        { name: "Sapling", price: 120, availability: "https://schema.org/OutOfStock" },
        { name: "Grapes", priceSpecification: { price: 85, unitCode: "KGM" } },
      ],
    });
  });

  it("skips empty prices, photos and description", () => {
    const data = varietyProduct(
      makeVarietyDetail({ products: [], photos: [], main_photo: null }),
      "u",
      "",
      labels,
    );
    expect(data).not.toHaveProperty("offers");
    expect(data).not.toHaveProperty("image");
    expect(data).not.toHaveProperty("description");
  });

  it("falls back to the main photo", () => {
    const data = varietyProduct(
      makeVarietyDetail({ photos: [], main_photo: makePhoto({ large: "http://api/main.webp" }) }),
      "u",
      "",
      labels,
    );
    expect(data.image).toEqual(["http://api/main.webp"]);
  });
});

describe("article and breadcrumbs", () => {
  it("describe news and articles", () => {
    expect(article({ title: "Start" }, "u", "news")).toEqual({
      "@context": "https://schema.org",
      "@type": "NewsArticle",
      headline: "Start",
      mainEntityOfPage: "u",
    });
    expect(
      article(
        {
          title: "How to",
          published_at: "2026-11-20",
          author: "O. D.",
          cover: { large: "c.webp" },
        },
        "u",
        "articles",
      ),
    ).toMatchObject({
      "@type": "Article",
      datePublished: "2026-11-20",
      author: { "@type": "Person", name: "O. D." },
      image: ["c.webp"],
    });
  });

  it("number the breadcrumb items", () => {
    expect(
      breadcrumbs([
        ["Home", "/"],
        ["Catalog", "/catalog"],
      ]).itemListElement,
    ).toEqual([
      { "@type": "ListItem", position: 1, name: "Home", item: "/" },
      { "@type": "ListItem", position: 2, name: "Catalog", item: "/catalog" },
    ]);
  });

  it("serialize without closing the script tag", () => {
    expect(serializeJsonLd({ name: "</script><b>" })).toBe('{"name":"\\u003c/script>\\u003cb>"}');
  });
});
