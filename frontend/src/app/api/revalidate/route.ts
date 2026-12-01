import { createHash, timingSafeEqual } from "node:crypto";

import { revalidateTag } from "next/cache";

import { CACHE_TAGS } from "@/lib/cache-tags";

const digest = (value: string) => createHash("sha256").update(value).digest();

/** Compare digests: they have equal lengths, which `timingSafeEqual` needs. */
function isAuthorized(request: Request): boolean {
  const secret = process.env.REVALIDATE_SECRET;
  const given = request.headers.get("x-revalidate-secret");
  return Boolean(secret && given) && timingSafeEqual(digest(given!), digest(secret!));
}

/**
 * Drop cached API data right after a change in the Django admin: `{"tags": ["catalog"]}`.
 *
 * `expire: 0` (instead of "max") makes the next visitor wait for fresh data, so the owner sees
 * the new price at once. The address is internal: behind nginx `/api` belongs to Django.
 */
export async function POST(request: Request): Promise<Response> {
  if (!isAuthorized(request)) return Response.json({ error: "forbidden" }, { status: 403 });

  const body: unknown = await request.json().catch(() => null);
  const tags = (body as { tags?: unknown } | null)?.tags;
  if (!Array.isArray(tags) || !tags.length || !tags.every((tag) => CACHE_TAGS.includes(tag))) {
    return Response.json({ error: "unknown tags" }, { status: 400 });
  }

  for (const tag of tags) revalidateTag(tag, { expire: 0 });
  return Response.json({ revalidated: tags });
}
