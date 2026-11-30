import { NextResponse, type NextRequest } from "next/server";

import { defaultLocale, LOCALE_COOKIE, splitLocale } from "@/i18n/config";
import { resolveLocaleRoute } from "@/i18n/routing";
import { apiUrl } from "@/lib/api/client";
import { createSlugIndex, detailRoute, MISSING_PATH, type SitemapEntries } from "@/lib/known-slugs";

const slugIndex = createSlugIndex(async () => {
  const response = await fetch(apiUrl("/api/content/sitemap/"), {
    headers: { Accept: "application/json" },
    signal: AbortSignal.timeout(2000),
  });
  if (!response.ok) throw new Error(`Sitemap request failed: ${response.status}`);
  return (await response.json()) as SitemapEntries;
});

export async function proxy(request: NextRequest) {
  const { pathname } = request.nextUrl;
  const action = resolveLocaleRoute(pathname, request.cookies.get(LOCALE_COOKIE)?.value);

  if (action.type === "redirect") {
    const url = request.nextUrl.clone();
    url.pathname = action.pathname;
    return NextResponse.redirect(url);
  }

  const { locale, path } = splitLocale(pathname);
  const route = detailRoute(path);
  if (route && (await slugIndex.isKnown(route.section, route.slug)) === false) {
    const url = request.nextUrl.clone();
    url.pathname = `/${locale ?? defaultLocale}${MISSING_PATH}`;
    return NextResponse.rewrite(url);
  }

  if (action.type === "next") return NextResponse.next();
  const url = request.nextUrl.clone();
  url.pathname = action.pathname;
  return NextResponse.rewrite(url);
}

export const config = {
  // Skip Next.js internals, API routes and files with an extension (images, favicon, ...).
  matcher: ["/((?!api|_next/static|_next/image|.*\\..*).*)"],
};
