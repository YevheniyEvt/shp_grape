import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { SalesWindow } from "@/lib/api/catalog";

import { pickWindow, SeasonBanner } from "./season-banner";
import { t } from "./test-utils";

const window = (overrides: Partial<SalesWindow> = {}): SalesWindow => ({
  kind: "grapes",
  opens_on: "2027-08-01",
  closes_on: "2027-10-31",
  banner: "",
  is_open: false,
  ...overrides,
});

const href = (path: string) => `/en${path}`;

describe("SeasonBanner", () => {
  it("prefers an open window", () => {
    const open = window({ is_open: true, kind: "sapling" });
    expect(pickWindow([window(), open])).toBe(open);
    expect(pickWindow([])).toBeNull();
  });

  it("announces an open window with a link to the offer", () => {
    render(
      <SeasonBanner
        windows={[window({ is_open: true, banner: "Fresh grapes!" })]}
        t={t}
        locale="en"
        href={href}
      />,
    );
    expect(screen.getByTestId("season-banner")).toHaveTextContent(
      "Fresh grapes! (until October 31, 2027)",
    );
    expect(screen.getByRole("link", { name: /View the offer/ })).toHaveAttribute(
      "href",
      "/en/catalog?kind=grapes",
    );
  });

  it("announces the next season without a link", () => {
    render(<SeasonBanner windows={[window()]} t={t} locale="en" href={href} />);
    expect(screen.getByTestId("season-banner")).toHaveTextContent(
      "Grape sales open soon (from August 1, 2027)",
    );
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });

  it("has default texts for other kinds and renders nothing without windows", () => {
    const { container, rerender } = render(
      <SeasonBanner
        windows={[window({ kind: "sapling", is_open: true })]}
        t={t}
        locale="en"
        href={href}
      />,
    );
    expect(container).toHaveTextContent("The sales season is open");
    rerender(
      <SeasonBanner windows={[window({ kind: "sapling" })]} t={t} locale="en" href={href} />,
    );
    expect(container).toHaveTextContent("The sales season opens soon");
    rerender(<SeasonBanner windows={[]} t={t} locale="en" href={href} />);
    expect(container).toBeEmptyDOMElement();
  });
});
