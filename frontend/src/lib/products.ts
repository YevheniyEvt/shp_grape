/**
 * Products of a variety (cuttings, saplings, grapes): labels, units and what a card offers.
 * Pure functions, shared by server and client components.
 */

import type { Translator } from "@/i18n/gettext";
import type { components } from "@/types/api";

export type ProductKind = components["schemas"]["ProductKindEnum"];
export type Unit = components["schemas"]["UnitEnum"];
/** A product as the API returns it with a variety. */
export type Offer = components["schemas"]["Offer"];

export const PRODUCT_KINDS: readonly ProductKind[] = ["cutting", "sapling", "grapes"];

export function isProductKind(value: unknown): value is ProductKind {
  return PRODUCT_KINDS.includes(value as ProductKind);
}

/** Grapes are sold by the kilogram, cuttings and saplings by the piece. */
export function unitOf(kind: string): Unit {
  return kind === "grapes" ? "kg" : "pcs";
}

export function kindLabel(t: Translator["t"], kind: string): string {
  if (kind === "grapes") return t("Grapes");
  return kind === "sapling" ? t("Sapling") : t("Cutting");
}

/** "3 pcs" or "3 kg". */
export function quantityLabel(t: Translator["t"], quantity: number, unit: Unit): string {
  return unit === "kg"
    ? t("%(count)s kg", { count: quantity })
    : t("%(count)s pcs", { count: quantity });
}

/** "per piece" or "per kg", shown next to a price. */
export function perUnitLabel(t: Translator["t"], unit: Unit): string {
  return unit === "kg" ? t("per kg") : t("per piece");
}

export function isInStock(offers: readonly Offer[] | undefined): boolean {
  return (offers ?? []).some((offer) => offer.orderable);
}

/** What the card button adds: the first product that can be ordered (cutting, sapling, grapes). */
export function cardOffer(offers: readonly Offer[] | undefined): Offer | null {
  return (offers ?? []).find((offer) => offer.orderable) ?? null;
}

/**
 * The "from" price of a card: the lowest price per piece; grapes (per kg) only when the variety
 * sells nothing by the piece, so a kilogram price is never compared with a piece price.
 */
export function cardPrice(
  offers: readonly Offer[] | undefined,
): { price: number; unit: Unit } | null {
  const list = offers ?? [];
  for (const unit of ["pcs", "kg"] as const) {
    const prices = list.filter((offer) => offer.unit === unit).map((offer) => offer.price);
    if (prices.length) return { price: Math.min(...prices), unit };
  }
  return null;
}
