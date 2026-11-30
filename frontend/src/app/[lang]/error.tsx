"use client";

import { RotateCwIcon } from "lucide-react";
import Link from "next/link";
import { useEffect } from "react";

import { Button } from "@/components/ui/button";
import { useT } from "@/i18n/client";
import { captureException } from "@/lib/sentry-client";

/** Error boundary of every page: keeps the header and footer, offers to try again. */
export default function ErrorPage({ error, retry }: { error: unknown; retry: () => void }) {
  const { t, href } = useT();
  const digest = error instanceof Error && "digest" in error ? String(error.digest) : null;

  useEffect(() => {
    // Server errors are reported by `onRequestError`; this catches errors of the browser.
    captureException(error);
  }, [error]);

  return (
    <section className="mx-auto flex max-w-7xl flex-col items-start gap-4 px-4 py-24">
      <p className="text-sm font-semibold text-primary">500</p>
      <h1 className="text-3xl font-semibold sm:text-4xl">{t("Something went wrong")}</h1>
      <p className="text-muted-foreground">
        {t("We already know about the problem. Please try again in a minute.")}
      </p>
      <div className="flex flex-wrap gap-3">
        <Button onClick={() => retry()}>
          <RotateCwIcon aria-hidden="true" />
          {t("Try again")}
        </Button>
        <Button variant="outline" asChild>
          <Link href={href("/")}>{t("Go to home page")}</Link>
        </Button>
      </div>
      {digest && (
        <p className="text-xs text-muted-foreground">
          {t("Error code: %(code)s", { code: digest })}
        </p>
      )}
    </section>
  );
}
