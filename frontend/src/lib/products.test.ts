import { describe, expect, it } from "vitest";

import { makeOffer, t } from "@/components/catalog/test-utils";

import {
  cardOffer,
  cardPrice,
  isInStock,
  isProductKind,
  kindLabel,
  perUnitLabel,
  quantityLabel,
  unitOf,
} from "./products";

describe("products", () => {
  it("knows kinds, units and labels", () => {
    expect(isProductKind("grapes")).toBe(true);
    expect(isProductKind("wine")).toBe(false);
    expect(unitOf("grapes")).toBe("kg");
    expect(unitOf("sapling")).toBe("pcs");
    expect([kindLabel(t, "cutting"), kindLabel(t, "sapling"), kindLabel(t, "grapes")]).toEqual([
      "Cutting",
      "Sapling",
      "Grapes",
    ]);
    expect(quantityLabel(t, 3, "kg")).toBe("3 kg");
    expect(quantityLabel(t, 3, "pcs")).toBe("3 pcs");
    expect([perUnitLabel(t, "kg"), perUnitLabel(t, "pcs")]).toEqual(["per kg", "per piece"]);
  });

  it("offers the first orderable product on a card", () => {
    const cutting = makeOffer({ orderable: false, reason: "out_of_stock" });
    const sapling = makeOffer({ kind: "sapling", price: 120 });
    expect(cardOffer([cutting, sapling])).toBe(sapling);
    expect(cardOffer([cutting])).toBeNull();
    expect(cardOffer(undefined)).toBeNull();
    expect(isInStock([cutting, sapling])).toBe(true);
    expect(isInStock([cutting])).toBe(false);
    expect(isInStock(undefined)).toBe(false);
  });

  it("never compares a kilogram price with a piece price", () => {
    const grapes = makeOffer({ kind: "grapes", price: 20 });
    expect(
      cardPrice([grapes, makeOffer({ price: 30 }), makeOffer({ kind: "sapling", price: 120 })]),
    ).toEqual({
      price: 30,
      unit: "pcs",
    });
    expect(cardPrice([grapes])).toEqual({ price: 20, unit: "kg" });
    expect(cardPrice([])).toBeNull();
    expect(cardPrice(undefined)).toBeNull();
  });
});
