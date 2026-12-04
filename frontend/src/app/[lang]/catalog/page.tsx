import type { Metadata } from "next";
import { Suspense } from "react";

import { CatalogResults } from "@/components/catalog/catalog-results";
import { CatalogSkeleton } from "@/components/catalog/catalog-skeleton";
import { SeasonBanner } from "@/components/catalog/season-banner";
import { catalogIndexing, pageAlternates } from "@/config/seo";
import { localizePath } from "@/i18n/config";
import { getTranslator } from "@/i18n/server";
import { getSalesWindows } from "@/lib/api/catalog";
import { parseCatalogQuery } from "@/lib/catalog-query";

export async function generateMetadata({
  searchParams,
}: PageProps<"/[lang]/catalog">): Promise<Metadata> {
  const { t, locale } = await getTranslator();
  // Filter combinations are not indexed; their canonical URL is the plain catalog.
  const { index, search } = catalogIndexing(parseCatalogQuery(await searchParams));
  return {
    title: t("Variety catalog"),
    description: t("Table grape varieties with photos, characteristics and prices."),
    alternates: pageAlternates("/catalog", locale, search),
    ...(!index && { robots: { index: false, follow: true } }),
  };
}

export default async function CatalogPage({ searchParams }: PageProps<"/[lang]/catalog">) {
  const { t, locale } = await getTranslator();
  const windows = await getSalesWindows(locale);

  return (
    <div className="mx-auto max-w-7xl px-4 py-10">
      <h1 className="mb-6 text-3xl font-semibold sm:text-4xl">{t("Variety catalog")}</h1>
      <div className="mb-6 empty:hidden">
        <SeasonBanner
          windows={windows}
          t={t}
          locale={locale}
          href={(path) => localizePath(path, locale)}
        />
      </div>
      {/* The title is prerendered; the list depends on the URL and streams in. */}
      <Suspense fallback={<CatalogSkeleton />}>
        <CatalogResults searchParams={searchParams} />
      </Suspense>
    </div>
  );
}
