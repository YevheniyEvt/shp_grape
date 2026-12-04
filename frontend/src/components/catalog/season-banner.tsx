import { ArrowRightIcon, CalendarDaysIcon } from "lucide-react";
import Link from "next/link";

import type { Locale } from "@/i18n/config";
import type { Translator } from "@/i18n/gettext";
import type { SalesWindow } from "@/lib/api/catalog";
import { formatDate } from "@/lib/format";

/** The window to announce: an open one first, otherwise the nearest one ahead. */
export function pickWindow(windows: readonly SalesWindow[]): SalesWindow | null {
  return windows.find((window) => window.is_open) ?? windows[0] ?? null;
}

function defaultText(t: Translator["t"], window: SalesWindow): string {
  if (window.kind === "grapes") {
    return window.is_open ? t("Grapes are on sale now") : t("Grape sales open soon");
  }
  return window.is_open ? t("The sales season is open") : t("The sales season opens soon");
}

/**
 * Season banner: the text from the admin (or a default one), the dates and a link to the
 * catalog filtered by the window's product kind. Renders nothing without a window.
 */
export function SeasonBanner({
  windows,
  t,
  locale,
  href,
}: {
  windows: readonly SalesWindow[];
  t: Translator["t"];
  locale: Locale;
  href: (path: string) => string;
}) {
  const window = pickWindow(windows);
  if (!window) return null;
  const dates = window.is_open
    ? t("until %(date)s", { date: formatDate(window.closes_on, locale) })
    : t("from %(date)s", { date: formatDate(window.opens_on, locale) });

  return (
    <aside
      aria-label={t("Sales season")}
      className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl bg-accent px-5 py-4 text-accent-foreground"
      data-testid="season-banner"
    >
      <CalendarDaysIcon className="size-5 shrink-0" aria-hidden="true" />
      <p className="font-medium">
        {window.banner || defaultText(t, window)}{" "}
        <span className="font-normal opacity-80">({dates})</span>
      </p>
      {window.is_open && (
        <Link
          href={href(`/catalog?kind=${window.kind}`)}
          className="ml-auto inline-flex items-center gap-1 text-sm font-semibold hover:underline"
        >
          {t("View the offer")}
          <ArrowRightIcon className="size-4" aria-hidden="true" />
        </Link>
      )}
    </aside>
  );
}
