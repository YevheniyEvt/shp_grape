import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { VarietyDetails } from "@/components/variety/variety-details";
import { pageAlternates } from "@/config/seo";
import { getTranslator } from "@/i18n/server";
import { getVariety } from "@/lib/api/catalog";
import { getSitemapEntries } from "@/lib/api/content";
import { plainText } from "@/lib/format";
import { staticParams } from "@/lib/known-slugs";

// Every slug is prerendered without <Suspense> (see the page below), so the dev validation of
// instant navigation, which wants `params` read inside <Suspense>, does not apply here.
export const instant = false;

export async function generateStaticParams() {
  return staticParams(await getSitemapEntries(), "varieties");
}

export async function generateMetadata({
  params,
}: PageProps<"/[lang]/catalog/[slug]">): Promise<Metadata> {
  const { slug } = await params;
  const { t, locale } = await getTranslator();
  const variety = await getVariety(locale, slug);
  if (!variety) notFound();

  const description =
    plainText(variety.description, 160) ||
    t("Grape variety %(name)s: photos, characteristics and prices.", { name: variety.name });
  const image = variety.main_photo;
  return {
    title: variety.name,
    description,
    alternates: pageAlternates(`/catalog/${slug}`, locale),
    openGraph: {
      title: variety.name,
      description,
      ...(image && {
        images: [
          {
            url: image.large,
            width: image.width ?? undefined,
            height: image.height ?? undefined,
            alt: image.alt,
          },
        ],
      }),
    },
  };
}

export default function VarietyPage({ params }: PageProps<"/[lang]/catalog/[slug]">) {
  return (
    <div className="mx-auto max-w-7xl px-4 py-8">
      {/* No <Suspense>: every slug is prerendered (generateStaticParams), so the content and
          its LCP photo are in the static HTML instead of a streamed chunk. */}
      <VarietyDetails params={params} />
    </div>
  );
}
