"use client";

import Link from "next/link";
import { useState } from "react";

import { AddToCartButton, type CartProduct } from "@/components/cart/add-to-cart-button";
import { QuantityInput } from "@/components/cart/quantity-input";
import { useT } from "@/i18n/client";
import { formatPrice } from "@/lib/format";
import {
  kindLabel,
  perUnitLabel,
  quantityLabel,
  type Offer,
  type ProductKind,
} from "@/lib/products";
import { cn } from "@/lib/utils";

import { NotifyForm } from "./notify-form";

/** Short status of a product: in stock, "N left", out of stock or out of season. */
function useOfferStatus() {
  const { t } = useT();
  return (offer: Offer): string => {
    if (offer.orderable) {
      return offer.stock_left !== null
        ? t("%(left)s left", { left: quantityLabel(t, offer.stock_left, offer.unit) })
        : t("in stock");
    }
    return offer.reason === "out_of_season" ? t("not in season") : t("out of stock");
  };
}

/**
 * Products of a variety: choose cuttings, saplings or grapes and a quantity (up to what is left),
 * then add to the cart. A product out of stock offers a back-in-stock email instead.
 */
export function PriceBlock({ product, offers }: { product: CartProduct; offers: Offer[] }) {
  const { t, locale, href } = useT();
  const status = useOfferStatus();
  const [kind, setKind] = useState<ProductKind | undefined>(
    (offers.find((offer) => offer.orderable) ?? offers[0])?.kind,
  );
  const [quantity, setQuantity] = useState(1);
  const selected = offers.find((offer) => offer.kind === kind);

  if (!offers.length) {
    return (
      <div className="grid gap-2 rounded-xl bg-card p-5 text-sm ring-1 ring-foreground/10">
        <p className="text-muted-foreground">{t("This variety is not available now.")}</p>
        <Link href={href("/preorder")} className="font-medium text-primary hover:underline">
          {t("Send a pre-order")}
        </Link>
      </div>
    );
  }

  return (
    <div className="grid gap-4 rounded-xl bg-card p-5 ring-1 ring-foreground/10">
      <div role="radiogroup" aria-label={t("Product type")} className="grid gap-2">
        {offers.map((offer) => {
          const checked = offer.kind === kind;
          return (
            <button
              key={offer.kind}
              type="button"
              role="radio"
              aria-checked={checked}
              onClick={() => {
                setKind(offer.kind);
                setQuantity(1);
              }}
              className={cn(
                "flex items-center justify-between gap-3 rounded-lg border px-4 py-3 text-left transition",
                checked ? "border-primary bg-primary/5" : "hover:border-primary/50",
                !offer.orderable && "text-muted-foreground",
              )}
            >
              <span className="font-medium">{kindLabel(t, offer.kind)}</span>
              <span className="text-sm">
                <span className="font-semibold">{formatPrice(offer.price, locale)}</span>{" "}
                {perUnitLabel(t, offer.unit)}{" "}
                <span
                  className={offer.orderable ? "text-accent-foreground" : "text-muted-foreground"}
                >
                  · {status(offer)}
                </span>
              </span>
            </button>
          );
        })}
      </div>

      {selected?.orderable && (
        <div className="flex flex-wrap items-center gap-3 print:hidden">
          <QuantityInput value={quantity} onChange={setQuantity} max={selected.available} />
          {selected.unit === "kg" && (
            <span className="text-sm text-muted-foreground">{t("kg")}</span>
          )}
          <span className="text-lg font-semibold" data-testid="total">
            {formatPrice(selected.price * quantity, locale)}
          </span>
          <AddToCartButton
            className="ml-auto"
            product={product}
            kind={selected.kind}
            price={selected.price}
            quantity={quantity}
          />
        </div>
      )}
      {selected?.reason === "out_of_stock" && (
        <NotifyForm slug={product.slug} kind={selected.kind} />
      )}
      {selected?.reason === "out_of_season" && (
        <p className="text-sm text-muted-foreground">
          {t("Orders are not taken in this season.")}{" "}
          <Link href={href("/preorder")} className="font-medium text-primary hover:underline">
            {t("Send a pre-order")}
          </Link>
        </p>
      )}
    </div>
  );
}
