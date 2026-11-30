/**
 * 301 redirects from the URLs of the previous site, so links and search positions are kept.
 *
 * Used by `next.config.ts` (`redirects()` run before the proxy), therefore this module has
 * no `@/` imports. The price list (`/files/price-list.doc`) is a route handler instead,
 * because its target comes from the site settings.
 */

/** Alphabet of the old catalog letter filter `/catalog/sym/key/<n>` (0-based). */
export const LEGACY_ALPHABET = Array.from("АБВГҐДЕЄЖЗИІЇЙКЛМНОПРСТУФХЦЧШЩЮЯ");

export type LegacyRedirect = {
  source: string;
  destination: string;
  statusCode: 301;
  has?: { type: "query"; key: string; value?: string }[];
};

const redirect = (
  source: string,
  destination: string,
  has?: LegacyRedirect["has"],
): LegacyRedirect => ({ source, destination, statusCode: 301, ...(has && { has }) });

export function legacyRedirects(): LegacyRedirect[] {
  return [
    redirect("/site/index", "/"),
    redirect("/site/contact", "/contacts"),
    redirect("/catalog/view/:slug", "/catalog/:slug"),
    ...LEGACY_ALPHABET.map((letter, index) =>
      redirect(`/catalog/sym/key/${index}`, `/catalog?letter=${letter}`),
    ),
    // Unknown letter numbers still land in the catalog.
    redirect("/catalog/sym/key/:n", "/catalog"),
    redirect("/catalog/advancedsearch", "/catalog"),
    redirect("/article", "/articles"),
    redirect("/article/:id", "/articles"),
    // `/order?fb=1` was the checkout of the cart; plain `/order` was the pre-order form.
    redirect("/order", "/cart", [{ type: "query", key: "fb", value: "1" }]),
    redirect("/order", "/preorder"),
  ];
}
