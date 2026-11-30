import { fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it } from "vitest";

import { I18nProvider } from "@/i18n/client";

import { DeferredLanguageSwitcher, DeferredMobileMenu } from "./deferred-menus";

const languages = [
  { code: "uk" as const, name: "Українська", is_default: true },
  { code: "en" as const, name: "English", is_default: false },
];

const wrap = (children: ReactNode) => (
  <I18nProvider locale="uk" catalog={{ catalog: {}, plural: null }}>
    {children}
  </I18nProvider>
);

describe("deferred menus", () => {
  it("open the language dropdown on the first click", async () => {
    render(wrap(<DeferredLanguageSwitcher languages={languages} />));
    const button = screen.getByRole("button", { name: "Change language" });
    expect(button).toHaveTextContent("uk");
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();

    fireEvent.focus(button);
    fireEvent.click(button);

    expect(await screen.findByRole("menuitem", { name: "English" })).toBeInTheDocument();
  });

  it("open the mobile menu on the first click", async () => {
    render(
      wrap(
        <DeferredMobileMenu
          nav={[{ href: "/catalog", label: "Catalog" }]}
          languages={languages}
          phones={["+380 00 000 00 00"]}
          email="info@example.com"
        />,
      ),
    );
    const button = screen.getByRole("button", { name: "Open menu" });
    fireEvent.pointerEnter(button);
    fireEvent.click(button);

    const dialog = await screen.findByRole("dialog", { name: "Menu" });
    expect(dialog).toHaveTextContent("info@example.com");
    expect(screen.getByRole("link", { name: "Catalog" })).toHaveAttribute("href", "/catalog");
  });
});
