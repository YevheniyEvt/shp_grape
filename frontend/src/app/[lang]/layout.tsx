import type { Metadata, Viewport } from "next";
import { Lora, Manrope } from "next/font/google";
import { preconnect } from "react-dom";

import { CartHydration } from "@/components/cart/cart-hydration";
import { Footer } from "@/components/layout/footer";
import { Header } from "@/components/layout/header";
import { SiteBackground } from "@/components/layout/site-background";
import { Toaster } from "@/components/ui/sonner";
import { I18nProvider } from "@/i18n/client";
import { locales } from "@/i18n/config";
import { getCatalog, getLocale, getTranslator } from "@/i18n/server";
import { indexingEnabled, siteUrl } from "@/config/seo";
import { siteName } from "@/config/site";
import { getSiteSettings } from "@/lib/api/content";

import "../globals.css";

const manrope = Manrope({
  variable: "--font-manrope",
  subsets: ["latin", "cyrillic"],
});

// Headings only: not preloaded, so its files do not compete with the LCP photo on slow
// networks (`display: swap` with the metric-adjusted fallback keeps the layout stable).
const lora = Lora({
  variable: "--font-lora",
  subsets: ["latin", "cyrillic"],
  preload: false,
});

export const viewport: Viewport = { themeColor: "#6b2d7b" };

export async function generateStaticParams() {
  return locales.map((lang) => ({ lang }));
}

export async function generateMetadata(): Promise<Metadata> {
  const { t, locale } = await getTranslator();
  const name = siteName((await getSiteSettings(locale)).site_name, { t });
  return {
    metadataBase: new URL(siteUrl()),
    // The demo is hidden from search engines until launch (`NEXT_PUBLIC_SITE_INDEXING`).
    ...(!indexingEnabled() && { robots: { index: false, follow: false } }),
    title: { default: name, template: `%s · ${name}` },
    description: t("Grape cuttings and seedlings of table varieties from our own vineyard."),
  };
}

export default async function RootLayout({ children }: LayoutProps<"/[lang]">) {
  const locale = await getLocale();
  // Photos come from the backend origin: open the connection before the LCP image is found.
  if (process.env.NEXT_PUBLIC_API_URL) preconnect(new URL(process.env.NEXT_PUBLIC_API_URL).origin);
  const [catalog, siteSettings] = await Promise.all([getCatalog(locale), getSiteSettings(locale)]);

  return (
    <html lang={locale} className={`${manrope.variable} ${lora.variable} h-full antialiased`}>
      <body className="flex min-h-full flex-col">
        <SiteBackground settings={siteSettings} />
        <I18nProvider locale={locale} catalog={catalog}>
          <Header />
          <main className="flex-1">{children}</main>
          <Footer />
          <CartHydration />
          <Toaster position="top-center" richColors closeButton />
        </I18nProvider>
      </body>
    </html>
  );
}
