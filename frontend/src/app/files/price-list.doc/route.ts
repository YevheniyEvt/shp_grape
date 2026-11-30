import { defaultLocale } from "@/i18n/config";
import { getSiteSettings } from "@/lib/api/content";

/**
 * The old site served the price list at `/files/price-list.doc`: send visitors to the current
 * file from the site settings (301), or to the contacts page while there is none (307).
 */
export async function GET(request: Request): Promise<Response> {
  const settings = await getSiteSettings(defaultLocale);
  if (settings.price_list) return Response.redirect(settings.price_list, 301);
  return Response.redirect(new URL("/contacts", request.url), 307);
}
