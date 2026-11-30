import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { I18nProvider } from "@/i18n/client";

import ErrorPage from "./[lang]/error";
import GlobalError from "./global-error";

describe("error pages", () => {
  it("offer to retry and show the error code", () => {
    const retry = vi.fn();
    const error = Object.assign(new Error("boom"), { digest: "12345" });
    render(
      <I18nProvider locale="en" catalog={{ catalog: {}, plural: null }}>
        <ErrorPage error={error} retry={retry} />
      </I18nProvider>,
    );

    expect(screen.getByRole("heading", { name: "Something went wrong" })).toBeInTheDocument();
    expect(screen.getByText("Error code: 12345")).toBeInTheDocument();
    expect(screen.queryByText("boom")).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Go to home page" })).toHaveAttribute("href", "/en");
    fireEvent.click(screen.getByRole("button", { name: /Try again/ }));
    expect(retry).toHaveBeenCalledOnce();
  });

  it("hide the code of non-Error values", () => {
    render(
      <I18nProvider locale="uk" catalog={{ catalog: {}, plural: null }}>
        <ErrorPage error="oops" retry={vi.fn()} />
      </I18nProvider>,
    );
    expect(screen.queryByText(/Error code/)).not.toBeInTheDocument();
  });

  it("render a bilingual last-resort page", () => {
    const retry = vi.fn();
    // The global error page renders its own <html>; render its body content only.
    const { container } = render(<GlobalError error={new Error("x")} retry={retry} />, {
      container: document.documentElement,
    });
    expect(container).toHaveTextContent("Щось пішло не так");
    expect(container).toHaveTextContent("Something went wrong");
    fireEvent.click(screen.getByRole("button"));
    expect(retry).toHaveBeenCalledOnce();
  });
});
