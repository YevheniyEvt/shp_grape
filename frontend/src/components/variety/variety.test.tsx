import { fireEvent, render, screen, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { makeOffer, makePhoto, makeVarietyDetail, t } from "@/components/catalog/test-utils";
import { I18nProvider } from "@/i18n/client";
import { clampQuantity } from "@/lib/cart/cart";

import { buildCharacteristics, CharacteristicsTable } from "./characteristics";
import { PriceBlock } from "./price-block";
import { VarietyGallery } from "./variety-gallery";
import { viewedKey, ViewCounter } from "./view-counter";

const product = { slug: "rubin", name: "Рубін", image: null };

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }) }));

const registerView = vi.fn();
const sendNotifyRequest = vi.fn().mockResolvedValue(null);
vi.mock("@/lib/api/orders", () => ({
  sendNotifyRequest: (...args: unknown[]) => sendNotifyRequest(...args),
}));

vi.mock("@/lib/api/views", () => ({ registerView: (slug: string) => registerView(slug) }));

function wrap(children: ReactNode) {
  return (
    <I18nProvider locale="uk" catalog={{ catalog: {}, plural: null }}>
      {children}
    </I18nProvider>
  );
}

const plain = (text: string | null | undefined) => text?.replace(/\s/g, " ");

describe("buildCharacteristics", () => {
  it("lists filled characteristics with units", () => {
    const rows = buildCharacteristics(makeVarietyDetail({ alt_names: "Аметист" }), t, "uk");
    const byLabel = Object.fromEntries(rows.map((row) => [row.label, row.value]));

    expect(byLabel).toMatchObject({
      Breeder: "О. Демченко",
      "Ripening period": "Ранній",
      Pulp: "Хрустка",
      "Bunch weight": "0,5–0,8 kg",
      "Berry size": "24–28 mm",
      "Disease susceptibility": "2,5–3 points",
      "Frost resistance": "down to -23 °C",
      "Also known as": "Аметист",
    });
    expect(byLabel).not.toHaveProperty("Growth vigour");
  });

  it("skips every empty value", () => {
    const rows = buildCharacteristics(
      makeVarietyDetail({
        author: "",
        ripening: null,
        berry_color: null,
        pulp: null,
        taste: null,
        bunch_weight_min: null,
        bunch_weight_max: null,
        berry_weight_min: null,
        berry_weight_max: null,
        berry_size_min: null,
        berry_size_max: null,
        disease_susceptibility_min: null,
        disease_susceptibility_max: null,
        frost_resistance: null,
      }),
      t,
      "en",
    );
    expect(rows).toEqual([]);
  });

  it("renders a table, or nothing without rows", () => {
    const { container, rerender } = render(
      <CharacteristicsTable rows={[{ label: "Taste", value: "Muscat" }]} caption="Specs" />,
    );
    expect(screen.getByRole("rowheader", { name: "Taste" })).toBeInTheDocument();
    rerender(<CharacteristicsTable rows={[]} caption="Specs" />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe("PriceBlock", () => {
  it("clamps the quantity", () => {
    expect(clampQuantity(0)).toBe(1);
    expect(clampQuantity(3.6)).toBe(4);
    expect(clampQuantity(500)).toBe(99);
    expect(clampQuantity(Number.NaN)).toBe(1);
  });

  it("selects an orderable product and caps the quantity at the stock", () => {
    render(
      wrap(
        <PriceBlock
          product={product}
          offers={[
            makeOffer({ orderable: false, reason: "out_of_stock" }),
            makeOffer({ kind: "sapling", price: 120, available: 5, stock_left: 5 }),
          ]}
        />,
      ),
    );

    expect(screen.getByRole("radio", { name: /Sapling/ })).toHaveAttribute("aria-checked", "true");
    expect(screen.getByRole("radio", { name: /Sapling/ })).toHaveTextContent("5 pcs left");

    fireEvent.click(screen.getByRole("button", { name: "Increase quantity" }));
    fireEvent.click(screen.getByRole("button", { name: "Increase quantity" }));
    expect(screen.getByRole("spinbutton", { name: "Quantity" })).toHaveValue(3);
    expect(plain(screen.getByTestId("total").textContent)).toBe("360 ₴");

    fireEvent.change(screen.getByRole("spinbutton"), { target: { value: "1000" } });
    expect(screen.getByRole("spinbutton")).toHaveValue(5);
    expect(screen.getByRole("button", { name: "Increase quantity" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Decrease quantity" }));
    expect(screen.getByRole("spinbutton")).toHaveValue(4);
  });

  it("offers a back-in-stock email for a product out of stock", async () => {
    render(
      wrap(
        <PriceBlock
          product={product}
          offers={[makeOffer({ kind: "sapling", orderable: false, reason: "out_of_stock" })]}
        />,
      ),
    );
    expect(screen.queryByRole("spinbutton")).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Tell me when it is back in stock"), {
      target: { value: "buyer@example.com" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Notify me" }));

    expect(await screen.findByRole("status")).toHaveTextContent("back in stock");
    expect(sendNotifyRequest).toHaveBeenCalledWith(
      { email: "buyer@example.com", website: "", variety: "rubin", kind: "sapling" },
      "uk",
    );
  });

  it("shows the server error of the back-in-stock form", async () => {
    sendNotifyRequest.mockResolvedValueOnce({
      kind: "validation",
      fields: { email: "Bad address." },
    });
    render(
      wrap(
        <PriceBlock
          product={product}
          offers={[makeOffer({ orderable: false, reason: "out_of_stock" })]}
        />,
      ),
    );
    fireEvent.change(screen.getByLabelText("Tell me when it is back in stock"), {
      target: { value: "buyer@example.com" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Notify me" }));
    expect(await screen.findByText("Bad address.")).toBeInTheDocument();
  });

  it("sells grapes by the kilogram and explains the season", () => {
    const { unmount } = render(
      wrap(<PriceBlock product={product} offers={[makeOffer({ kind: "grapes", price: 85 })]} />),
    );
    expect(screen.getByRole("radio", { name: /Grapes/ })).toHaveTextContent("per kg");
    expect(screen.getByText("kg")).toBeInTheDocument();
    unmount();

    render(
      wrap(
        <PriceBlock
          product={product}
          offers={[makeOffer({ kind: "grapes", orderable: false, reason: "out_of_season" })]}
        />,
      ),
    );
    expect(screen.getByRole("radio", { name: /Grapes/ })).toHaveTextContent("not in season");
    expect(screen.getByRole("link", { name: "Send a pre-order" })).toHaveAttribute(
      "href",
      "/preorder",
    );
  });

  it("explains when nothing is sold", () => {
    render(wrap(<PriceBlock product={product} offers={[]} />));
    expect(screen.getByText("This variety is not available now.")).toBeInTheDocument();
    expect(screen.queryByRole("radio")).not.toBeInTheDocument();
  });
});

describe("VarietyGallery", () => {
  it("shows a placeholder without photos", () => {
    render(wrap(<VarietyGallery photos={[]} name="X" />));
    expect(screen.getByTestId("photo-placeholder")).toBeInTheDocument();
  });

  it("switches the large photo and opens the lightbox", async () => {
    const photos = [
      makePhoto({ id: 1, alt: "First", medium: "http://api/1.webp" }),
      makePhoto({ id: 2, alt: "Second", medium: "http://api/2.webp" }),
    ];
    render(wrap(<VarietyGallery photos={photos} name="Аметист" />));

    const main = screen.getByRole("button", { name: "Open photo 1 of 2" });
    expect(within(main).getByRole("img")).toHaveAttribute("src", "http://api/1.webp");

    fireEvent.click(screen.getByRole("button", { name: "Show photo 2" }));
    const switched = screen.getByRole("button", { name: "Open photo 2 of 2" });
    expect(within(switched).getByRole("img")).toHaveAttribute("src", "http://api/2.webp");

    // The lightbox is loaded on demand (`next/dynamic`).
    expect(screen.queryByRole("button", { name: "Close" })).not.toBeInTheDocument();
    fireEvent.click(switched);
    expect(await screen.findByRole("button", { name: "Close" })).toBeInTheDocument();
  });
});

describe("ViewCounter", () => {
  beforeEach(() => {
    registerView.mockReset();
    sessionStorage.clear();
  });

  it("counts a view once per session", () => {
    const { unmount } = render(<ViewCounter slug="rankovyi-ametyst" />);
    unmount();
    render(<ViewCounter slug="rankovyi-ametyst" />);

    expect(registerView).toHaveBeenCalledTimes(1);
    expect(registerView).toHaveBeenCalledWith("rankovyi-ametyst");
    expect(sessionStorage.getItem(viewedKey("rankovyi-ametyst"))).toBe("1");
  });

  it("still counts when storage is blocked", () => {
    const getItem = vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    render(<ViewCounter slug="x" />);
    expect(registerView).toHaveBeenCalledWith("x");
    getItem.mockRestore();
  });
});
