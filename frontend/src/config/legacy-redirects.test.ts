import { describe, expect, it } from "vitest";

import { LEGACY_ALPHABET, legacyRedirects } from "./legacy-redirects";

const find = (source: string) => legacyRedirects().filter((item) => item.source === source);

describe("legacyRedirects", () => {
  it("are all permanent (301)", () => {
    expect(legacyRedirects().every((item) => item.statusCode === 301)).toBe(true);
  });

  it("map the old pages to the new ones", () => {
    expect(find("/site/index")[0].destination).toBe("/");
    expect(find("/site/contact")[0].destination).toBe("/contacts");
    expect(find("/catalog/view/:slug")[0].destination).toBe("/catalog/:slug");
    expect(find("/catalog/advancedsearch")[0].destination).toBe("/catalog");
    expect(find("/article")[0].destination).toBe("/articles");
    expect(find("/article/:id")[0].destination).toBe("/articles");
  });

  it("send the old cart checkout to the cart and the plain form to the pre-order", () => {
    const [checkout, preorder] = find("/order");
    expect(checkout).toMatchObject({
      destination: "/cart",
      has: [{ type: "query", key: "fb", value: "1" }],
    });
    expect(preorder.destination).toBe("/preorder");
    expect(preorder.has).toBeUndefined();
  });

  it("turn letter numbers into the letter filter, before the catch-all", () => {
    const letters = legacyRedirects().filter((item) => item.source.startsWith("/catalog/sym/"));
    expect(letters).toHaveLength(LEGACY_ALPHABET.length + 1);
    expect(letters[0]).toMatchObject({
      source: "/catalog/sym/key/0",
      destination: "/catalog?letter=А",
    });
    expect(letters.at(-1)).toMatchObject({
      source: "/catalog/sym/key/:n",
      destination: "/catalog",
    });
  });
});
