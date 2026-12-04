import { createTranslator } from "@/i18n/gettext";
import type { Photo, VarietyDetail, VarietyListItem } from "@/lib/api/catalog";
import type { Offer } from "@/lib/products";

/** Translator without a catalog: returns the English msgids. */
export const { t, nt } = createTranslator(null);

export function makePhoto(overrides: Partial<Photo> = {}): Photo {
  return {
    id: 1,
    alt: "Photo",
    width: 1200,
    height: 900,
    thumb: "http://api/media/thumb.webp",
    medium: "http://api/media/medium.webp",
    large: "http://api/media/large.webp",
    ...overrides,
  };
}

/** A product of a variety; in stock unless overridden. */
export function makeOffer(overrides: Partial<Offer> = {}): Offer {
  const kind = overrides.kind ?? "cutting";
  return {
    kind,
    unit: kind === "grapes" ? "kg" : "pcs",
    price: 30,
    orderable: true,
    available: overrides.orderable === false ? 0 : 50,
    stock_left: null,
    reason: null,
    ...overrides,
  };
}

export function makeVariety(overrides: Partial<VarietyListItem> = {}): VarietyListItem {
  return {
    id: 1,
    slug: "rankovyi-ametyst",
    name: "Ранковий Аметист",
    main_photo: makePhoto(),
    ripening: { slug: "rannii", name: "Ранній" },
    berry_color: { slug: "fioletovyi", name: "Фіолетовий" },
    bunch_weight_min: 0.5,
    bunch_weight_max: 0.8,
    berry_weight_min: 8,
    berry_weight_max: 10,
    frost_resistance: -23,
    products: [
      makeOffer({ kind: "cutting", price: 30, available: 50 }),
      makeOffer({ kind: "sapling", price: 120, orderable: false, reason: "out_of_stock" }),
    ],
    is_featured: false,
    ...overrides,
  };
}

export function makeVarietyDetail(overrides: Partial<VarietyDetail> = {}): VarietyDetail {
  return {
    ...makeVariety(),
    alt_names: "",
    author: "О. Демченко",
    pulp: { slug: "khrustka", name: "Хрустка" },
    taste: { slug: "muskatnyi", name: "Мускатний" },
    vigor: null,
    berry_size_min: 24,
    berry_size_max: 28,
    disease_susceptibility_min: 2.5,
    disease_susceptibility_max: 3,
    description: "<p>Опис</p>",
    photos: [makePhoto(), makePhoto({ id: 2, alt: "Second" })],
    videos: [],
    views_count: 5,
    similar: [],
    ...overrides,
  };
}
